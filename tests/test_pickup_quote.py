from copy import deepcopy

from bakeryhold.pickup_quote.service import inspect, materialize, run
from bakeryhold.runtime import instant


ROWS = [{'id': 'rack-a', 'cabinet': 'n-02', 'enabled': True, 'location': '北入口二柜', 'grace': 15},
 {'id': 'rack-b', 'cabinet': 'n-03', 'enabled': True, 'location': '北入口三柜', 'grace': 10}]
UPSTREAM = {'sku_holds': {'items': ['roll-tray', 'rye-set'],
               'reasons': {},
               'remaining': {'roll-tray': 4, 'rye-set': 5},
               'stock': {'roll-tray': {'id': 'roll-stock',
                                       'sku': 'roll-tray',
                                       'cabinet': 'n-03',
                                       'units': 4,
                                       'opens': '2026-12-01T07:50:00.000000+00:00',
                                       'usable_until': '2026-12-01T10:00:00.000000+00:00',
                                       'suspended': False},
                         'rye-set': {'id': 'rye-stock',
                                     'sku': 'rye-set',
                                     'cabinet': 'n-02',
                                     'units': 6,
                                     'opens': '2026-12-01T07:50:00.000000+00:00',
                                     'usable_until': '2026-12-01T11:00:00.000000+00:00',
                                     'suspended': False}},
               'pickup': '2026-12-01T09:30:00.000000+00:00'}}
QUERY = {'query': 'bread rye',
 'district': 'north',
 'pickup': '2026-12-01T09:30:00Z',
 'servings': 3,
 'at': '2026-12-01T08:00:00Z'}
AT = instant(QUERY['at'])
EXPECTED = {'items': ['roll-tray', 'rye-set']}


def test_current_pickup_quote_decision_matches_reference():
    receipt = inspect(deepcopy(ROWS), QUERY, UPSTREAM, AT)
    assert receipt['evaluated'] == len(ROWS)
    assert receipt['rejected'] == []
    for key, value in EXPECTED.items():
        assert receipt['decision'][key] == value


def test_duplicate_identifiers_leave_previous_revision_intact():
    accepted, rejected = materialize(ROWS, [ROWS[0], dict(ROWS[0], operation='remove')], allow_remove=True)
    assert sorted(row['id'] for row in accepted) == sorted(row['id'] for row in ROWS)
    assert [item['reason'] for item in rejected] == ['ambiguous_identifier', 'ambiguous_identifier']


def test_invalid_supplier_value_is_quarantined_at_its_row():
    accepted, rejected = materialize([], [dict(ROWS[0], cabinet=None), *ROWS[1:]], allow_remove=False)
    assert {row['id'] for row in accepted} == {row['id'] for row in ROWS[1:]}
    assert len(rejected) == 1
    assert rejected[0]['row'] == 1
    assert rejected[0]['reason'].startswith('cabinet:')


def test_temporal_window_is_half_open():
    effective, _ = materialize([], [dict(row, ends=QUERY['at']) for row in ROWS], allow_remove=False)
    assert len(effective) == len(ROWS)
    assert run(effective, QUERY, UPSTREAM, AT) == run([], QUERY, UPSTREAM, AT)


def test_delta_withdrawal_removes_only_its_object():
    baseline, _ = materialize([], ROWS, allow_remove=False)
    removed = ROWS[0]['id']
    accepted, rejected = materialize(baseline, [{'id': removed, 'operation': 'remove'}], allow_remove=True)
    assert [row['id'] for row in accepted] == sorted(row['id'] for row in baseline if row['id'] != removed)
    unchanged, duplicate = materialize(accepted, [{'id': removed, 'operation': 'remove'}], allow_remove=True)
    assert rejected == []
    assert duplicate[0]['reason'] == 'unknown_withdrawal'
    assert unchanged == accepted


def test_disabled_cabinet_cannot_issue_pickup_instructions():
    rows, request, upstream = deepcopy((ROWS, QUERY, UPSTREAM))
    rows[1]["enabled"] = False
    decision = inspect(rows, request, upstream, AT)['decision']
    assert decision["items"] == ["rye-set"]
    assert decision["reasons"]["roll-tray"] == "cabinet_policy_unavailable"
