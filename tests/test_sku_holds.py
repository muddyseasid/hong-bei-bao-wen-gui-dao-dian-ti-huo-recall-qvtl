from copy import deepcopy

from bakeryhold.sku_holds.service import inspect, materialize, run
from bakeryhold.runtime import instant


ROWS = [{'id': 'existing-loaf',
  'sku': 'rye-set',
  'cabinet': 'n-02',
  'units': 1,
  'released': False,
  'hold_until': '2026-12-01T23:59:00Z'},
 {'id': 'other-cabinet',
  'sku': 'roll-tray',
  'cabinet': 'n-05',
  'units': 4,
  'released': False,
  'hold_until': '2026-12-01T23:59:00Z'}]
UPSTREAM = {'shelf_availability': {'items': ['roll-tray', 'rye-set'],
                        'reasons': {},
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
                        'pickup': '2026-12-01T09:30:00.000000+00:00',
                        'servings': 3}}
QUERY = {'query': 'bread rye',
 'district': 'north',
 'pickup': '2026-12-01T09:30:00Z',
 'servings': 3,
 'at': '2026-12-01T08:00:00Z'}
AT = instant(QUERY['at'])
EXPECTED = {'items': ['roll-tray', 'rye-set']}


def test_current_sku_holds_decision_matches_reference():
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
    accepted, rejected = materialize([], [dict(ROWS[0], sku=None), *ROWS[1:]], allow_remove=False)
    assert {row['id'] for row in accepted} == {row['id'] for row in ROWS[1:]}
    assert len(rejected) == 1
    assert rejected[0]['row'] == 1
    assert rejected[0]['reason'].startswith('sku:')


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


def test_expired_hold_cannot_exhaust_pickup_supply():
    rows, request, upstream = deepcopy((ROWS, QUERY, UPSTREAM))
    rows[0].update(units=6, hold_until="2026-12-01T08:00:00Z")
    decision = inspect(rows, request, upstream, AT)['decision']
    assert decision["remaining"]["rye-set"] == 6
