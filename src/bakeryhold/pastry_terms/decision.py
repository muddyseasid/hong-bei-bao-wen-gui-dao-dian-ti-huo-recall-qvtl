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
    stock = [entry for entry in rows if entry['district'] == intent['district']
             and entry['servings'] >= intent['servings'] and 0 < entry['strength'] <= 5]
    scores = product_scores(stock, set(intent['items']))
    return outcome(ranked(scores), reasons=intent['reasons'], text_scores=scores,
                   district=intent['district'], servings=intent['servings'], pickup=intent['pickup'])
