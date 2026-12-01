from ..semantics import categories, magnitudes, page_records, toggles, update_impact, use_filters
from .contracts import Field, live


def shelf_availability_distribution(records):
    snapshot = {}
    sku_samples = (item['sku'] for item in records)
    snapshot['sku'] = categories(sku_samples)
    cabinet_samples = (item['cabinet'] for item in records)
    snapshot['cabinet'] = categories(cabinet_samples)
    units_samples = (item['units'] for item in records)
    snapshot['units'] = magnitudes(units_samples)
    opens_samples = (item['opens'] for item in records)
    snapshot['opens'] = magnitudes(opens_samples)
    usable_until_samples = (item['usable_until'] for item in records)
    snapshot['usable_until'] = magnitudes(usable_until_samples)
    suspended_samples = (item['suspended'] for item in records)
    snapshot['suspended'] = toggles(suspended_samples)
    return snapshot


def review(previous, proposed):
    impact = update_impact(previous, proposed, metrics=shelf_availability_distribution)
    impact["prior_warnings"] = shelf_availability_warnings(previous)
    impact["current_warnings"] = shelf_availability_warnings(proposed)
    return impact


def shelf_availability_warnings(entries):
    warnings = []
    for entry in entries:
        signals = []
        if entry['opens'] >= entry['usable_until']:
            signals.append('warming_deadline_precedes_opening')
        if entry['suspended'] and entry['units'] > 0:
            signals.append('suspended_cabinet_has_residual_stock')
        if entry['units'] < 0:
            signals.append('negative_cabinet_units')
        if signals:
            warnings.append({'id': entry['id'], 'conditions': signals})
    return warnings


def shelf_availability_filters(record, query):
    if 'sku' in query and record.get('sku') != query['sku']:
        return False
    if 'cabinet' in query and record.get('cabinet') != query['cabinet']:
        return False
    if 'units_minimum' in query:
        threshold = query['units_minimum']
        if 'units' not in record or record['units'] < threshold:
            return False
    if 'units_maximum' in query:
        threshold = query['units_maximum']
        if 'units' not in record or record['units'] > threshold:
            return False
    if 'opens_minimum' in query:
        threshold = query['opens_minimum']
        if 'opens' not in record or record['opens'] < threshold:
            return False
    if 'opens_maximum' in query:
        threshold = query['opens_maximum']
        if 'opens' not in record or record['opens'] > threshold:
            return False
    if 'usable_until_minimum' in query:
        threshold = query['usable_until_minimum']
        if 'usable_until' not in record or record['usable_until'] < threshold:
            return False
    if 'usable_until_maximum' in query:
        threshold = query['usable_until_maximum']
        if 'usable_until' not in record or record['usable_until'] > threshold:
            return False
    if 'suspended' in query and record.get('suspended') != query['suspended']:
        return False
    return True


def normalize_shelf_availability_filters(options):
    filters = {}
    if 'sku' in options:
        filters['sku'] = Field('sku', 'text', True).parse(options['sku'])
    if 'cabinet' in options:
        filters['cabinet'] = Field('cabinet', 'text', True).parse(options['cabinet'])
    if 'units_minimum' in options:
        filters['units_minimum'] = Field('units_minimum', 'integer', True).parse(options['units_minimum'])
    if 'units_maximum' in options:
        filters['units_maximum'] = Field('units_maximum', 'integer', True).parse(options['units_maximum'])
    if 'units_minimum' in filters and 'units_maximum' in filters:
        if filters['units_minimum'] > filters['units_maximum']:
            raise ValueError('units:invalid_range')
    if 'opens_minimum' in options:
        filters['opens_minimum'] = Field('opens_minimum', 'instant', True).parse(options['opens_minimum'])
    if 'opens_maximum' in options:
        filters['opens_maximum'] = Field('opens_maximum', 'instant', True).parse(options['opens_maximum'])
    if 'opens_minimum' in filters and 'opens_maximum' in filters:
        if filters['opens_minimum'] > filters['opens_maximum']:
            raise ValueError('opens:invalid_range')
    if 'usable_until_minimum' in options:
        filters['usable_until_minimum'] = Field('usable_until_minimum', 'instant', True).parse(options['usable_until_minimum'])
    if 'usable_until_maximum' in options:
        filters['usable_until_maximum'] = Field('usable_until_maximum', 'instant', True).parse(options['usable_until_maximum'])
    if 'usable_until_minimum' in filters and 'usable_until_maximum' in filters:
        if filters['usable_until_minimum'] > filters['usable_until_maximum']:
            raise ValueError('usable_until:invalid_range')
    if 'suspended' in options:
        filters['suspended'] = Field('suspended', 'flag', True).parse(options['suspended'])
    return filters


def browse(rows, options, at):
    offset, limit, after_id = use_filters(options, {
        'sku',
        'cabinet',
        'units_minimum',
        'units_maximum',
        'opens_minimum',
        'opens_maximum',
        'usable_until_minimum',
        'usable_until_maximum',
        'suspended',
    })
    query = normalize_shelf_availability_filters(options)
    matching = [record for record in rows if live(record, at) and shelf_availability_filters(record, query)]
    return page_records(matching, offset, limit, after_id)
