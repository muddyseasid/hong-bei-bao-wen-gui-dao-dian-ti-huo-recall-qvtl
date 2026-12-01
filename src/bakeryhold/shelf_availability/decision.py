from collections import defaultdict

from ..semantics import outcome


def lots_for(records, pickup, packs):
    if any(item['suspended'] for item in records):
        return None, 'suspended_sku'
    live = [entry for entry in records if entry['opens'] <= pickup < entry['usable_until']]
    if not live:
        return None, 'outside_hot_window'
    lots = []
    for entry in live:
        pack = entry.get('pack_servings') or packs.get(entry['sku']) or 1
        lots.append(dict(entry, pack_servings=pack, capacity=entry['units'] * pack))
    if not lots:
        return None, 'outside_hot_window'
    return lots, None


def evaluate(rows, request, upstream, at):
    recalled = upstream['neighborhood_picks']
    packs = recalled.get('pack_servings', {})
    stock = defaultdict(list)
    for entry in rows:
        stock[entry['sku']].append(entry)
    usable, lots, reasons = {}, {}, dict(recalled['reasons'])
    for sku in recalled['items']:
        candidate, issue = lots_for(stock[sku], recalled['pickup'], packs)
        if issue:
            reasons[sku] = issue
            continue
        usable[sku] = min(candidate, key=lambda entry: (entry['usable_until'], entry['id']))
        lots[sku] = sorted(candidate, key=lambda entry: (entry['usable_until'], entry['id']))
    return outcome(usable, reasons=reasons, stock=usable, lots=lots, pack_servings=packs,
                   pickup=recalled['pickup'], servings=recalled['servings'])
