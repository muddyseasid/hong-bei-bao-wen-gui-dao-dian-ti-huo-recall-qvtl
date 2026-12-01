from ..semantics import categories, magnitudes, page_records, toggles, update_impact, use_filters
from .contracts import Field, live


def pickup_quote_distribution(records):
    snapshot = {}
    cabinet_samples = (item['cabinet'] for item in records)
    snapshot['cabinet'] = categories(cabinet_samples)
    enabled_samples = (item['enabled'] for item in records)
    snapshot['enabled'] = toggles(enabled_samples)
    location_samples = (item['location'] for item in records)
    snapshot['location'] = categories(location_samples)
    grace_samples = (item['grace'] for item in records)
    snapshot['grace'] = magnitudes(grace_samples)
    return snapshot


def review(previous, proposed):
    impact = update_impact(previous, proposed, metrics=pickup_quote_distribution)
    impact["prior_warnings"] = pickup_quote_warnings(previous)
    impact["current_warnings"] = pickup_quote_warnings(proposed)
    return impact


def pickup_quote_warnings(entries):
    warnings = []
    for entry in entries:
        signals = []
        if not 0 < entry['grace'] <= 60:
            signals.append('counter_grace_exceeds_cabinet_limit')
        if len(entry['location']) < 3:
            signals.append('short_handoff_location')
        if not entry['enabled']:
            signals.append('inactive_counter_policy')
        if signals:
            warnings.append({'id': entry['id'], 'conditions': signals})
    return warnings


def pickup_quote_filters(record, query):
    if 'cabinet' in query and record.get('cabinet') != query['cabinet']:
        return False
    if 'enabled' in query and record.get('enabled') != query['enabled']:
        return False
    if 'location' in query and record.get('location') != query['location']:
        return False
    if 'grace_minimum' in query:
        threshold = query['grace_minimum']
        if 'grace' not in record or record['grace'] < threshold:
            return False
    if 'grace_maximum' in query:
        threshold = query['grace_maximum']
        if 'grace' not in record or record['grace'] > threshold:
            return False
    return True


def normalize_pickup_quote_filters(options):
    filters = {}
    if 'cabinet' in options:
        filters['cabinet'] = Field('cabinet', 'text', True).parse(options['cabinet'])
    if 'enabled' in options:
        filters['enabled'] = Field('enabled', 'flag', True).parse(options['enabled'])
    if 'location' in options:
        filters['location'] = Field('location', 'text', True).parse(options['location'])
    if 'grace_minimum' in options:
        filters['grace_minimum'] = Field('grace_minimum', 'integer', True).parse(options['grace_minimum'])
    if 'grace_maximum' in options:
        filters['grace_maximum'] = Field('grace_maximum', 'integer', True).parse(options['grace_maximum'])
    if 'grace_minimum' in filters and 'grace_maximum' in filters:
        if filters['grace_minimum'] > filters['grace_maximum']:
            raise ValueError('grace:invalid_range')
    return filters


def browse(rows, options, at):
    offset, limit, after_id = use_filters(options, {
        'cabinet',
        'enabled',
        'location',
        'grace_minimum',
        'grace_maximum',
    })
    query = normalize_pickup_quote_filters(options)
    matching = [record for record in rows if live(record, at) and pickup_quote_filters(record, query)]
    return page_records(matching, offset, limit, after_id)
