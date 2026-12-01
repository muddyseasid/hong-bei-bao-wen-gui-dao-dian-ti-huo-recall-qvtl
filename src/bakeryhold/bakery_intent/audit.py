from ..semantics import categories, magnitudes, page_records, toggles, update_impact, use_filters
from .contracts import Field, live


def bakery_intent_distribution(records):
    snapshot = {}
    term_samples = (item['term'] for item in records)
    snapshot['term'] = categories(term_samples)
    replacement_samples = (item['replacement'] for item in records)
    snapshot['replacement'] = categories(replacement_samples)
    district_samples = (item['district'] for item in records)
    snapshot['district'] = categories(district_samples)
    max_party_samples = (item['max_party'] for item in records)
    snapshot['max_party'] = magnitudes(max_party_samples)
    return snapshot


def review(previous, proposed):
    impact = update_impact(previous, proposed, metrics=bakery_intent_distribution)
    impact["prior_warnings"] = bakery_intent_warnings(previous)
    impact["current_warnings"] = bakery_intent_warnings(proposed)
    return impact


def bakery_intent_warnings(entries):
    warnings = []
    for entry in entries:
        signals = []
        if not 1 <= entry['max_party'] <= 40:
            signals.append('pack_sizes_outside_pickup_limit')
        if entry['term'] == entry['replacement']:
            signals.append('synonym_is_already_canonical')
        if len(entry['term'].split()) != 1:
            signals.append('synonym_consumes_multiple_tokens')
        if signals:
            warnings.append({'id': entry['id'], 'conditions': signals})
    return warnings


def bakery_intent_filters(record, query):
    if 'term' in query and record.get('term') != query['term']:
        return False
    if 'replacement' in query and record.get('replacement') != query['replacement']:
        return False
    if 'district' in query and record.get('district') != query['district']:
        return False
    if 'max_party_minimum' in query:
        threshold = query['max_party_minimum']
        if 'max_party' not in record or record['max_party'] < threshold:
            return False
    if 'max_party_maximum' in query:
        threshold = query['max_party_maximum']
        if 'max_party' not in record or record['max_party'] > threshold:
            return False
    return True


def normalize_bakery_intent_filters(options):
    filters = {}
    if 'term' in options:
        filters['term'] = Field('term', 'text', True).parse(options['term'])
    if 'replacement' in options:
        filters['replacement'] = Field('replacement', 'text', True).parse(options['replacement'])
    if 'district' in options:
        filters['district'] = Field('district', 'text', True).parse(options['district'])
    if 'max_party_minimum' in options:
        filters['max_party_minimum'] = Field('max_party_minimum', 'integer', True).parse(options['max_party_minimum'])
    if 'max_party_maximum' in options:
        filters['max_party_maximum'] = Field('max_party_maximum', 'integer', True).parse(options['max_party_maximum'])
    if 'max_party_minimum' in filters and 'max_party_maximum' in filters:
        if filters['max_party_minimum'] > filters['max_party_maximum']:
            raise ValueError('max_party:invalid_range')
    return filters


def browse(rows, options, at):
    offset, limit, after_id = use_filters(options, {
        'term',
        'replacement',
        'district',
        'max_party_minimum',
        'max_party_maximum',
    })
    query = normalize_bakery_intent_filters(options)
    matching = [record for record in rows if live(record, at) and bakery_intent_filters(record, query)]
    return page_records(matching, offset, limit, after_id)
