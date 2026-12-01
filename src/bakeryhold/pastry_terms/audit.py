from ..semantics import categories, magnitudes, page_records, toggles, update_impact, use_filters
from .contracts import Field, live


def pastry_terms_distribution(records):
    snapshot = {}
    sku_samples = (item['sku'] for item in records)
    snapshot['sku'] = categories(sku_samples)
    district_samples = (item['district'] for item in records)
    snapshot['district'] = categories(district_samples)
    terms_samples = (item['terms'] for item in records)
    snapshot['terms'] = categories(term for terms in terms_samples for term in terms)
    servings_samples = (item['servings'] for item in records)
    snapshot['servings'] = magnitudes(servings_samples)
    strength_samples = (item['strength'] for item in records)
    snapshot['strength'] = magnitudes(strength_samples)
    return snapshot


def review(previous, proposed):
    impact = update_impact(previous, proposed, metrics=pastry_terms_distribution)
    impact["prior_warnings"] = pastry_terms_warnings(previous)
    impact["current_warnings"] = pastry_terms_warnings(proposed)
    return impact


def pastry_terms_warnings(entries):
    warnings = []
    for entry in entries:
        signals = []
        if entry['servings'] < 1:
            signals.append('pack_cannot_serve_anyone')
        if not entry['terms']:
            signals.append('missing_menu_search_terms')
        if not 0 < entry['strength'] <= 5:
            signals.append('lexical_boost_out_of_bounds')
        if signals:
            warnings.append({'id': entry['id'], 'conditions': signals})
    return warnings


def pastry_terms_filters(record, query):
    if 'sku' in query and record.get('sku') != query['sku']:
        return False
    if 'district' in query and record.get('district') != query['district']:
        return False
    if 'terms_has' in query and query['terms_has'] not in record.get('terms', ()):
        return False
    if 'servings_minimum' in query:
        threshold = query['servings_minimum']
        if 'servings' not in record or record['servings'] < threshold:
            return False
    if 'servings_maximum' in query:
        threshold = query['servings_maximum']
        if 'servings' not in record or record['servings'] > threshold:
            return False
    if 'strength_minimum' in query:
        threshold = query['strength_minimum']
        if 'strength' not in record or record['strength'] < threshold:
            return False
    if 'strength_maximum' in query:
        threshold = query['strength_maximum']
        if 'strength' not in record or record['strength'] > threshold:
            return False
    return True


def normalize_pastry_terms_filters(options):
    filters = {}
    if 'sku' in options:
        filters['sku'] = Field('sku', 'text', True).parse(options['sku'])
    if 'district' in options:
        filters['district'] = Field('district', 'text', True).parse(options['district'])
    if 'terms_has' in options:
        filters['terms_has'] = Field('terms_has', 'text', True).parse(options['terms_has'])
    if 'servings_minimum' in options:
        filters['servings_minimum'] = Field('servings_minimum', 'integer', True).parse(options['servings_minimum'])
    if 'servings_maximum' in options:
        filters['servings_maximum'] = Field('servings_maximum', 'integer', True).parse(options['servings_maximum'])
    if 'servings_minimum' in filters and 'servings_maximum' in filters:
        if filters['servings_minimum'] > filters['servings_maximum']:
            raise ValueError('servings:invalid_range')
    if 'strength_minimum' in options:
        filters['strength_minimum'] = Field('strength_minimum', 'decimal', True).parse(options['strength_minimum'])
    if 'strength_maximum' in options:
        filters['strength_maximum'] = Field('strength_maximum', 'decimal', True).parse(options['strength_maximum'])
    if 'strength_minimum' in filters and 'strength_maximum' in filters:
        if filters['strength_minimum'] > filters['strength_maximum']:
            raise ValueError('strength:invalid_range')
    return filters


def browse(rows, options, at):
    offset, limit, after_id = use_filters(options, {
        'sku',
        'district',
        'terms_has',
        'servings_minimum',
        'servings_maximum',
        'strength_minimum',
        'strength_maximum',
    })
    query = normalize_pastry_terms_filters(options)
    matching = [record for record in rows if live(record, at) and pastry_terms_filters(record, query)]
    return page_records(matching, offset, limit, after_id)
