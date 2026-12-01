from collections import Counter

from ..semantics import outcome


def active_holds(rows, at):
    reserved = Counter()
    for reservation in rows:
        if reservation['released'] or reservation['hold_until'] <= at:
            continue
        if reservation['units'] > 0:
            reserved[reservation['sku'], reservation['cabinet']] += reservation['units']
    return reserved


def available_lots(records, reserved, sku, pack_map):
    result = []
    for entry in records:
        pack = entry.get('pack_servings') or pack_map.get(sku) or 1
        units = max(0, entry['units'] - reserved[sku, entry['cabinet']])
        result.append(dict(entry, pack_servings=pack, available_units=units, available=units * pack))
    return result


def evaluate(rows, request, upstream, at):
    supply = upstream['shelf_availability']
    reserved = active_holds(rows, at)
    reasons = dict(supply['reasons'])
    pack_map = supply.get('pack_servings', {})
    remaining, picks, lots = {}, [], {}
    for sku in supply['items']:
        slot = supply['stock'][sku]
        candidate = available_lots(supply.get('lots', {}).get(sku, [slot]), reserved, sku, pack_map)
        total = sum(entry['available'] for entry in candidate)
        if total < supply['servings']:
            reasons[sku] = 'held_inventory'
            continue
        remaining[sku] = total
        lots[sku] = candidate
        picks.append(sku)
    return outcome(picks, reasons=reasons, remaining=remaining, stock=supply['stock'],
                   lots=lots, pack_servings=supply.get('pack_servings', {}),
                   pickup=supply['pickup'], servings=supply['servings'])
