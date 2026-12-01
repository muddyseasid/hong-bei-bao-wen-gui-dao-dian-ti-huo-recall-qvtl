from collections import Counter

from ..semantics import outcome, ranked


def product_scores(stock, query):
    document_frequency = Counter(term for row in stock for term in set(row['terms']))
    relevance = {}
    for item in stock:
        matched = query.intersection(item['terms'])
        if not matched:
            continue
        score = sum(1 / document_frequency[term] for term in sorted(matched)) * item['strength']
        sku = item['sku']
        relevance[sku] = max(relevance.get(sku, 0), score)
    return relevance


def evaluate(rows, request, upstream, at):
    intent = upstream['bakery_intent']
    # A pack smaller than the party is still useful: several packs can share one table.
    # Keep the pack size so later stages can add units up to the requested servings.
    stock = [entry for entry in rows if entry['district'] == intent['district']
             and entry['servings'] >= 1 and 0 < entry['strength'] <= 5]
    scores = product_scores(stock, set(intent['items']))
    packs = {}
    for entry in stock:
        if entry['sku'] in scores:
            packs[entry['sku']] = max(packs.get(entry['sku'], 0), entry['servings'])
    return outcome(ranked(scores), reasons=intent['reasons'], text_scores=scores, pack_servings=packs,
                   district=intent['district'], servings=intent['servings'], pickup=intent['pickup'])
