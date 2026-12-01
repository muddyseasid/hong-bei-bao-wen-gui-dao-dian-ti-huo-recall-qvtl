from collections import defaultdict

from ..runtime import instant
from ..semantics import count, outcome, text, words


def substitutions(rows, location, servings):
    selected = defaultdict(set)
    for mapping in rows:
        if mapping['district'] == location and servings <= mapping['max_party']:
            selected[mapping['term'].casefold()].add(mapping['replacement'].casefold())
    return selected


def evaluate(rows, request, upstream, at):
    district = text(request, 'district')
    servings = count(request, 'servings', lower=1, upper=40)
    pickup = instant(request['pickup'])
    if pickup < at:
        raise ValueError('pickup cannot predate search')
    folded = substitutions(rows, district, servings)
    rewritten, conflicts = [], {}
    for term in words(text(request, 'query')):
        matches = folded[term]
        if len(matches) > 1:
            conflicts[term] = 'conflicting_store_aliases'
        rewritten.append(next(iter(matches)) if len(matches) == 1 else term)
    return outcome(dict.fromkeys(rewritten), reasons=conflicts, district=district, servings=servings,
                   pickup=pickup)
