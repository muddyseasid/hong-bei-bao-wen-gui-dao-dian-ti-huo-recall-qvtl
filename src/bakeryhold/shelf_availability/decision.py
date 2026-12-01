from collections import defaultdict

from ..semantics import outcome


def cabinet_status(records, pickup, servings):
    if any(item['suspended'] for item in records):
        return None, 'suspended_sku'
    live = [entry for entry in records if entry['opens'] <= pickup < entry['usable_until']]
    if not live:
        return None, 'outside_hot_window'
    qualified = [entry for entry in live if entry['units'] >= servings]
    if not qualified:
        return None, 'not_enough_servings'
    return min(qualified, key=lambda entry: (entry['usable_until'], entry['id'])), None


def evaluate(rows, request, upstream, at):
    recalled = upstream['neighborhood_picks']
    stock = defaultdict(list)
    for entry in rows:
        stock[entry['sku']].append(entry)
    usable, reasons = {}, dict(recalled['reasons'])
    for sku in recalled['items']:
        entry, issue = cabinet_status(stock[sku], recalled['pickup'], recalled['servings'])
        if issue:
            reasons[sku] = issue
        else:
            usable[sku] = entry
    return outcome(usable, reasons=reasons, stock=usable, pickup=recalled['pickup'],
                   servings=recalled['servings'])
