from ..semantics import outcome, ranked, union_ranks


def past_orders(rows, now, district):
    order_feed = {}
    for purchase in rows:
        if purchase['district'] != district or purchase['observed'] > now:
            continue
        if not purchase['availability'] or purchase['orders'] <= 0:
            continue
        sku = purchase['sku']
        signature = (purchase['observed'], purchase['orders'])
        if sku not in order_feed or signature > order_feed[sku]:
            order_feed[sku] = signature
    return ranked({sku: value[1] for sku, value in order_feed.items()})


def evaluate(rows, request, upstream, at):
    lexical = upstream['pastry_terms']
    habit = past_orders(rows, at, lexical['district'])
    # Prefer the store's observed lane when both candidates have identical fused scores.
    blended, score = union_ranks(lexical['items'], habit)
    precedence = {sku: position for position, sku in enumerate(habit)}
    blended.sort(key=lambda sku: (-score[sku], precedence.get(sku, len(habit)), sku))
    return outcome(blended, reasons=lexical['reasons'], history=habit, fused=score,
                   pack_servings=lexical.get('pack_servings', {}),
                   servings=lexical['servings'], pickup=lexical['pickup'])
