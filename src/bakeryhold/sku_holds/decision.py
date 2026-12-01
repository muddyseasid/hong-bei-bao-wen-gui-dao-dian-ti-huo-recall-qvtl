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


def evaluate(rows, request, upstream, at):
    supply = upstream['shelf_availability']
    reserved = active_holds(rows, at)
    reasons = dict(supply['reasons'])
    remaining, picks = {}, []
    for sku in supply['items']:
        slot = supply['stock'][sku]
        available = max(0, slot['units'] - reserved[sku, slot['cabinet']])
        if available < supply['servings']:
            reasons[sku] = 'held_inventory'
            continue
        remaining[sku] = available
        picks.append(sku)
    return outcome(picks, reasons=reasons, remaining=remaining, stock=supply['stock'],
                   pickup=supply['pickup'])
