from ..semantics import categories, magnitudes, page_records, toggles, update_impact, use_filters
from .contracts import Field, live


def sku_holds_distribution(records):
    snapshot = {}
    sku_samples = (item['sku'] for item in records)
    snapshot['sku'] = categories(sku_samples)
    cabinet_samples = (item['cabinet'] for item in records)
    snapshot['cabinet'] = categories(cabinet_samples)
    units_samples = (item['units'] for item in records)
    snapshot['units'] = magnitudes(units_samples)
    released_samples = (item['released'] for item in records)
    snapshot['released'] = toggles(released_samples)
    hold_until_samples = (item['hold_until'] for item in records)
    snapshot['hold_until'] = magnitudes(hold_until_samples)
    return snapshot


def review(previous, proposed):
    impact = update_impact(previous, proposed, metrics=sku_holds_distribution)
    impact["prior_warnings"] = sku_holds_warnings(previous)
    impact["current_warnings"] = sku_holds_warnings(proposed)
    return impact


def sku_holds_warnings(entries):
    warnings = []
    for entry in entries:
        signals = []
        if entry['units'] <= 0:
            signals.append('hold_covers_no_servings')
        if entry['released'] and entry['units'] > 0:
            signals.append('hold_release_has_reserved_units')
        if 'starts' in entry and entry['hold_until'] <= entry['starts']:
            signals.append('reservation_expiry_before_start')
        if signals:
            warnings.append({'id': entry['id'], 'conditions': signals})
    return warnings


def sku_holds_filters(record, query):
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
    if 'released' in query and record.get('released') != query['released']:
        return False
    if 'hold_until_minimum' in query:
        threshold = query['hold_until_minimum']
        if 'hold_until' not in record or record['hold_until'] < threshold:
            return False
    if 'hold_until_maximum' in query:
        threshold = query['hold_until_maximum']
        if 'hold_until' not in record or record['hold_until'] > threshold:
            return False
    return True


def normalize_sku_holds_filters(options):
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
    if 'released' in options:
        filters['released'] = Field('released', 'flag', True).parse(options['released'])
    if 'hold_until_minimum' in options:
        filters['hold_until_minimum'] = Field('hold_until_minimum', 'instant', True).parse(options['hold_until_minimum'])
    if 'hold_until_maximum' in options:
        filters['hold_until_maximum'] = Field('hold_until_maximum', 'instant', True).parse(options['hold_until_maximum'])
    if 'hold_until_minimum' in filters and 'hold_until_maximum' in filters:
        if filters['hold_until_minimum'] > filters['hold_until_maximum']:
            raise ValueError('hold_until:invalid_range')
    return filters


def browse(rows, options, at):
    offset, limit, after_id = use_filters(options, {
        'sku',
        'cabinet',
        'units_minimum',
        'units_maximum',
        'released',
        'hold_until_minimum',
        'hold_until_maximum',
    })
    query = normalize_sku_holds_filters(options)
    matching = [record for record in rows if live(record, at) and sku_holds_filters(record, query)]
    return page_records(matching, offset, limit, after_id)
