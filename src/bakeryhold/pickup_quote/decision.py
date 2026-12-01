from datetime import datetime, timedelta

from ..semantics import count, outcome


def collect_spots(rows):
    blocked = {row['cabinet'] for row in rows if not row['enabled']}
    return {row['cabinet']: row for row in rows if row['cabinet'] not in blocked and 0 < row['grace'] <= 60}


def legacy(confirmed, locations, reasons):
    """Older upstream shape: one quoted lot per recalled SKU."""
    instructions, items = [], []
    for sku in confirmed['items']:
        batch = confirmed['stock'][sku]
        spot = locations.get(batch['cabinet'])
        if not spot:
            reasons[sku] = 'cabinet_policy_unavailable'
            continue
        pickup = datetime.fromisoformat(confirmed['pickup']) + timedelta(minutes=spot['grace'])
        deadline = min(pickup, datetime.fromisoformat(batch['usable_until']))
        instructions.append({'sku': sku, 'cabinet': spot['location'], 'collect_before': deadline.isoformat(),
                             'spare_units': confirmed['remaining'][sku]})
        items.append(sku)
    return instructions, items


def catalog(confirmed, locations):
    """Flatten available lots into whole-pack units that can be collected at a counter."""
    pack_map = confirmed.get('pack_servings', {})
    result = []
    for sku in confirmed['items']:
        entries = confirmed.get('lots', {}).get(sku)
        if entries is None:
            slot = confirmed['stock'][sku]
            pack = pack_map.get(sku, 1)
            units = confirmed['remaining'].get(sku, slot['units'])
            entries = [dict(slot, pack_servings=pack, available_units=units)]
        for entry in entries:
            spot = locations.get(entry['cabinet'])
            pack = entry.get('pack_servings') or pack_map.get(sku, 1)
            units = entry.get('available_units', entry['units'])
            if spot is None or units <= 0:
                continue
            result.append({'id': entry['id'], 'sku': sku, 'cabinet': entry['cabinet'],
                           'location': spot['location'], 'pack_servings': pack,
                           'available_units': units, 'available': units * pack,
                           'usable_until': entry['usable_until']})
    return result


def draw(entries, needed):
    """Take whole packs from ordered lots until the requested servings are met."""
    chosen = []
    for entry in entries:
        if needed <= 0:
            break
        pack = entry['pack_servings']
        units = min(entry['available_units'], -(-needed // pack))
        take = units * pack
        if take <= 0:
            continue
        chosen.append({'sku': entry['sku'], 'cabinet': entry['cabinet'], 'lot': entry['id'],
                       'units': units, 'pack_servings': pack, 'servings': take,
                       'available_units': entry['available_units'],
                       'usable_until': entry['usable_until']})
        needed -= take
    return chosen, max(0, needed)


def batched(entries):
    """Fold repeated packs from the same lot into one instruction."""
    merged, seen = [], {}
    for batch in entries:
        slot = seen.get(batch['lot'])
        if slot is None:
            seen[batch['lot']] = len(merged)
            merged.append(dict(batch))
        else:
            merged[slot]['units'] += 1
            merged[slot]['servings'] += batch['pack_servings']
    return merged


def single_lane(available, party):
    """Whole boxes from one counter: fewest stops, but the last batch can be oversized."""
    plans = []
    for sku in dict.fromkeys(entry['sku'] for entry in available):
        for cabinet in dict.fromkeys(entry['cabinet'] for entry in available if entry['sku'] == sku):
            entries = sorted((entry for entry in available
                              if entry['sku'] == sku and entry['cabinet'] == cabinet),
                             key=lambda entry: (entry['usable_until'], entry['id']))
            chosen, short = draw(entries, party)
            if not short and chosen:
                plans.append(chosen)
    return plans


def tight_plan(available, party):
    """Exact whole-pack selection: fewest servings >= party, then fewest cabinets and stops.

    Bounded coins make this a small knapsack: every lot offers at most ``pack <= party`` copies
    before it is exhausted, so the state space stays tiny for a breakfast table.
    """
    coins = []
    for entry in available:
        pack = entry['pack_servings']
        if pack <= 0:
            continue
        copies = min(entry['available_units'], -(-party // pack))
        coins.extend([entry] * copies)
    reach = {0: ((), 0, (), [])}
    for entry in coins:
        pack = entry['pack_servings']
        update = {}
        for total, (cabinets, items, signature, chosen) in reach.items():
            nxt = total + pack
            if nxt > party + pack:
                continue
            rooms = tuple(sorted(set(cabinets) | {entry['cabinet']}, key=str))
            key = (len(rooms), items + 1, signature + ((entry['id'],),))
            if nxt in update and update[nxt][:3] <= key:
                continue
            update[nxt] = (rooms, items + 1, signature + ((entry['id'],),),
                           chosen + [{'sku': entry['sku'], 'cabinet': entry['cabinet'],
                                      'lot': entry['id'], 'units': 1,
                                      'pack_servings': pack, 'servings': pack,
                                      'available_units': entry['available_units'],
                                      'usable_until': entry['usable_until']}])
        for total, value in update.items():
            if total not in reach or value[:3] < reach[total][:3]:
                reach[total] = value
    completions = [total for total in reach if total >= party]
    if not completions:
        return None
    chosen = reach[min(completions)][3]
    return batched(chosen)


def candidate_plans(available, party):
    """Whole-pack combinations whose servings add up to the party size, at least one per style."""
    plans = []
    tight = tight_plan(available, party)
    if tight:
        plans.append(tight)
    plans.extend(single_lane(available, party))
    unique, seen = [], set()
    for plan in plans:
        signature = tuple((batch['lot'], batch['units']) for batch in plan)
        if signature not in seen:
            seen.add(signature)
            unique.append(plan)
    return unique


def route(plan, locations, promised):
    """Counter instructions whose collect-by time never runs past the original promise.

    The grounded counter holds stock only until the hot window closes; the party was promised
    the pick-up time in the request, so a later slot is not an executable instruction. Grace can
    shorten nothing beyond that promise, so the min() is against the promise, not against it.
    """
    promise = datetime.fromisoformat(promised)
    instructions = []
    for batch in plan:
        spot = locations.get(batch['cabinet'])
        if spot is None:
            return None
        deadline = min(promise, datetime.fromisoformat(batch['usable_until']))
        instructions.append({'sku': batch['sku'], 'cabinet': spot['location'], 'lot': batch['lot'],
                             'units': batch['units'], 'pack_servings': batch['pack_servings'],
                             'servings': batch['servings'], 'collect_before': deadline.isoformat(),
                             'spare_units': batch['available_units'] - batch['units']})
    return instructions


def evaluate(rows, request, upstream, at):
    confirmed = upstream['sku_holds']
    locations = collect_spots(rows)
    reasons = dict(confirmed['reasons'])
    limit = count(request, 'limit', 3, upper=12)
    promised = confirmed['pickup']
    if 'lots' not in confirmed:
        instructions, items = legacy(confirmed, locations, reasons)
        instructions = instructions[:limit]
        items = items[:limit]
        return outcome(items, reasons=reasons, pickup_quotes=instructions,
                       plans=[{'items': instructions}] if instructions else [],
                       complete=bool(instructions), party=confirmed.get('servings'),
                       action='browse' if instructions else 'no_eligible_pickup')
    party = confirmed.get('servings', request.get('servings'))
    available = catalog(confirmed, locations)
    quoted = [sku for sku in confirmed['items'] if any(entry['sku'] == sku for entry in available)]
    for sku in confirmed['items']:
        if sku not in quoted and sku not in reasons:
            reasons[sku] = 'cabinet_policy_unavailable'
    plans = []
    for plan in candidate_plans(available, party):
        instructions = route(plan, locations, promised)
        if instructions is None:
            continue
        total = sum(instruction['servings'] for instruction in instructions)
        plans.append({'items': instructions, 'servings': total, 'extra_servings': total - party,
                      'cabinets': list(dict.fromkeys(instruction['cabinet'] for instruction in instructions))})
    plans.sort(key=lambda plan: (plan['extra_servings'], len(plan['cabinets']), len(plan['items']),
                                 tuple((item['cabinet'], item['lot'], item['units']) for item in plan['items'])))
    plans = plans[:limit]
    if not plans:
        best = sum(entry['available'] for entry in available)
        return outcome([], reasons=reasons, pickup_quotes=[], plans=[], lots=available,
                       complete=False, party=party, short_servings=max(0, party - best),
                       pickup=promised, action='no_eligible_pickup')
    return outcome(quoted, reasons=reasons, pickup_quotes=plans[0]['items'], plans=plans, lots=available,
                   complete=True, party=party, short_servings=0, pickup=promised, action='browse')
