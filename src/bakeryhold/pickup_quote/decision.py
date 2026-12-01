from datetime import datetime, timedelta

from ..semantics import count, outcome


def collect_spots(rows):
    blocked = {row['cabinet'] for row in rows if not row['enabled']}
    return {row['cabinet']: row for row in rows if row['cabinet'] not in blocked and 0 < row['grace'] <= 60}


def evaluate(rows, request, upstream, at):
    confirmed = upstream['sku_holds']
    locations = collect_spots(rows)
    reasons = dict(confirmed['reasons'])
    limit = count(request, 'limit', 3, upper=12)
    instructions = []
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
    instructions = instructions[:limit]
    return outcome([record['sku'] for record in instructions], reasons=reasons,
                   pickup_quotes=instructions, action='browse' if instructions else 'no_eligible_pickup')
