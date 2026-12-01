from copy import deepcopy
from datetime import timedelta

from bakeryhold.pickup_quote.decision import catalog, candidate_plans, evaluate, route
from bakeryhold.pickup_quote.service import inspect
from bakeryhold.runtime import instant


def spot(cabinet, location, grace=15):
    return {'id': f'rack-{cabinet}', 'cabinet': cabinet, 'enabled': True, 'location': location, 'grace': grace}


ROWS = [spot('n-02', '北入口二柜'), spot('n-03', '北入口三柜')]
PICKUP = '2026-12-01T09:30:00.000000+00:00'
QUERY = {'query': 'bread rye', 'district': 'north', 'pickup': '2026-12-01T09:30:00Z',
         'servings': 6, 'at': '2026-12-01T08:00:00Z'}
AT = instant(QUERY['at'])


def lot(identifier, sku, cabinet, pack, units, until='2026-12-01T11:00:00.000000+00:00'):
    return {'id': identifier, 'sku': sku, 'cabinet': cabinet, 'units': units,
            'pack_servings': pack, 'available_units': units, 'available': units * pack,
            'usable_until': until}


def upstream(lots, remaining, stock, pack_map, servings=6):
    return {'sku_holds': {'items': sorted({entry['sku'] for group in lots.values() for entry in group}),
                          'reasons': {},
                          'remaining': remaining, 'stock': stock, 'lots': lots,
                          'pack_servings': pack_map, 'pickup': PICKUP, 'servings': servings}}


def test_two_small_packs_complete_the_table_even_though_neither_pack_is_enough():
    lots = {'rye-set': [lot('rye-stock', 'rye-set', 'n-02', 3, 1)],
            'roll-tray': [lot('roll-stock', 'roll-tray', 'n-03', 4, 1)]}
    stock = {sku: records[0] for sku, records in lots.items()}
    upstream_data = upstream(lots, {'rye-set': 3, 'roll-tray': 4}, stock, {'rye-set': 3, 'roll-tray': 4})
    decision = inspect(deepcopy(ROWS), QUERY, upstream_data, AT)['decision']
    assert decision['complete'] is True
    assert decision['plans'][0]['servings'] >= 6
    # Neither pack alone reaches six, so the plan must combine two counters.
    assert set(decision['plans'][0]['cabinets']) == {'北入口二柜', '北入口三柜'}
    used = {(item['sku'], item['units']) for plan in decision['plans'] for item in plan['items']}
    assert used == {('rye-set', 1), ('roll-tray', 1)}


def test_a_single_whole_box_ships_fewer_cabinets_and_is_offered_too():
    lots = {'rye-set': [lot('rye-stock', 'rye-set', 'n-02', 3, 2)],
            'roll-tray': [lot('roll-stock', 'roll-tray', 'n-03', 4, 2)]}
    stock = {sku: records[0] for sku, records in lots.items()}
    upstream_data = upstream(lots, {'rye-set': 6, 'roll-tray': 8}, stock, {'rye-set': 3, 'roll-tray': 4})
    decision = inspect(deepcopy(ROWS), QUERY, upstream_data, AT)['decision']
    plans = decision['plans']
    assert any(len(plan['cabinets']) == 1 and plan['servings'] == 6 for plan in plans)


def test_split_plan_tracks_the_party_size_better_than_an_oversized_box():
    lots = {'rye-set': [lot('rye-stock', 'rye-set', 'n-02', 3, 3)],
            'roll-tray': [lot('roll-stock', 'roll-tray', 'n-03', 4, 2)]}
    stock = {sku: records[0] for sku, records in lots.items()}
    request = dict(QUERY, servings=7)
    upstream_data = upstream(lots, {'rye-set': 9, 'roll-tray': 8}, stock,
                             {'rye-set': 3, 'roll-tray': 4}, servings=7)
    decision = inspect(deepcopy(ROWS), request, upstream_data, AT)['decision']
    tight = decision['plans'][0]
    assert tight['servings'] == 7
    assert tight['extra_servings'] == 0


def test_collect_time_never_exceeds_the_promised_pickup():
    lots = {'rye-set': [lot('rye-stock', 'rye-set', 'n-02', 3, 2,
                            until='2026-12-01T10:00:00.000000+00:00')]}
    stock = {'rye-set': lots['rye-set'][0]}
    upstream_data = upstream(lots, {'rye-set': 6}, stock, {'rye-set': 3})
    decision = inspect(deepcopy(ROWS), QUERY, upstream_data, AT)['decision']
    assert decision['complete'] is True
    assert instant(decision['pickup']) == instant(PICKUP)
    for collection in decision['pickup_quotes']:
        assert instant(collection['collect_before']) <= instant(PICKUP)


def test_collect_time_is_capped_by_hot_window_before_grace():
    lots = {'rye-set': [lot('rye-stock', 'rye-set', 'n-02', 3, 2,
                            until='2026-12-01T09:05:00.000000+00:00')]}
    stock = {'rye-set': lots['rye-set'][0]}
    upstream_data = upstream(lots, {'rye-set': 6}, stock, {'rye-set': 3})
    decision = inspect(deepcopy(ROWS), QUERY, upstream_data, AT)['decision']
    for collection in decision['pickup_quotes']:
        assert instant(collection['collect_before']) <= instant('2026-12-01T09:05:00Z')


def test_candidates_are_whole_packs_and_never_share_a_lot_between_plans():
    lots = {'rye-set': [lot('rye-stock', 'rye-set', 'n-02', 3, 2)],
            'roll-tray': [lot('roll-stock', 'roll-tray', 'n-03', 4, 2)]}
    stock = {sku: records[0] for sku, records in lots.items()}
    available = catalog(upstream(lots, {}, stock, {'rye-set': 3, 'roll-tray': 4})['sku_holds'],
                        collect_spots_select())
    plans = candidate_plans(available, 6)
    assert plans
    for plan in plans:
        assert sum(batch['servings'] for batch in plan) >= 6
        for batch in plan:
            assert batch['units'] * batch['pack_servings'] == batch['servings']
            assert 0 < batch['units'] <= batch['available_units']
            assert batch['units'] <= next(entry['available_units'] for entry in available
                                          if entry['id'] == batch['lot'])


def collect_spots_select():
    from bakeryhold.pickup_quote.decision import collect_spots
    return collect_spots(deepcopy(ROWS))
