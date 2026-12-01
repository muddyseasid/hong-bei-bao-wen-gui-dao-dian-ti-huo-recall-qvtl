from ..semantics import categories, magnitudes, page_records, toggles, update_impact, use_filters
from .contracts import Field, live


def neighborhood_picks_distribution(records):
    snapshot = {}
    sku_samples = (item['sku'] for item in records)
    snapshot['sku'] = categories(sku_samples)
    district_samples = (item['district'] for item in records)
    snapshot['district'] = categories(district_samples)
    orders_samples = (item['orders'] for item in records)
    snapshot['orders'] = magnitudes(orders_samples)
    availability_samples = (item['availability'] for item in records)
    snapshot['availability'] = toggles(availability_samples)
    observed_samples = (item['observed'] for item in records)
    snapshot['observed'] = magnitudes(observed_samples)
    return snapshot


def review(previous, proposed):
    impact = update_impact(previous, proposed, metrics=neighborhood_picks_distribution)
    impact["prior_warnings"] = neighborhood_picks_warnings(previous)
    impact["current_warnings"] = neighborhood_picks_warnings(proposed)
    return impact


def neighborhood_picks_warnings(entries):
    warnings = []
    for entry in entries:
        signals = []
        if entry['orders'] < 0:
            signals.append('impossible_previous_sales')
        if not entry['availability'] and entry['orders'] > 0:
            signals.append('unavailable_sku_has_orders')
        if entry['district'] == '*':
            signals.append('missing_history_district')
        if signals:
            warnings.append({'id': entry['id'], 'conditions': signals})
    return warnings


def neighborhood_picks_filters(record, query):
    if 'sku' in query and record.get('sku') != query['sku']:
        return False
    if 'district' in query and record.get('district') != query['district']:
        return False
    if 'orders_minimum' in query:
        threshold = query['orders_minimum']
        if 'orders' not in record or record['orders'] < threshold:
            return False
    if 'orders_maximum' in query:
        threshold = query['orders_maximum']
        if 'orders' not in record or record['orders'] > threshold:
            return False
    if 'availability' in query and record.get('availability') != query['availability']:
        return False
    if 'observed_minimum' in query:
        threshold = query['observed_minimum']
        if 'observed' not in record or record['observed'] < threshold:
            return False
    if 'observed_maximum' in query:
        threshold = query['observed_maximum']
        if 'observed' not in record or record['observed'] > threshold:
            return False
    return True


def normalize_neighborhood_picks_filters(options):
    filters = {}
    if 'sku' in options:
        filters['sku'] = Field('sku', 'text', True).parse(options['sku'])
    if 'district' in options:
        filters['district'] = Field('district', 'text', True).parse(options['district'])
    if 'orders_minimum' in options:
        filters['orders_minimum'] = Field('orders_minimum', 'integer', True).parse(options['orders_minimum'])
    if 'orders_maximum' in options:
        filters['orders_maximum'] = Field('orders_maximum', 'integer', True).parse(options['orders_maximum'])
    if 'orders_minimum' in filters and 'orders_maximum' in filters:
        if filters['orders_minimum'] > filters['orders_maximum']:
            raise ValueError('orders:invalid_range')
    if 'availability' in options:
        filters['availability'] = Field('availability', 'flag', True).parse(options['availability'])
    if 'observed_minimum' in options:
        filters['observed_minimum'] = Field('observed_minimum', 'instant', True).parse(options['observed_minimum'])
    if 'observed_maximum' in options:
        filters['observed_maximum'] = Field('observed_maximum', 'instant', True).parse(options['observed_maximum'])
    if 'observed_minimum' in filters and 'observed_maximum' in filters:
        if filters['observed_minimum'] > filters['observed_maximum']:
            raise ValueError('observed:invalid_range')
    return filters


def browse(rows, options, at):
    offset, limit, after_id = use_filters(options, {
        'sku',
        'district',
        'orders_minimum',
        'orders_maximum',
        'availability',
        'observed_minimum',
        'observed_maximum',
    })
    query = normalize_neighborhood_picks_filters(options)
    matching = [record for record in rows if live(record, at) and neighborhood_picks_filters(record, query)]
    return page_records(matching, offset, limit, after_id)
