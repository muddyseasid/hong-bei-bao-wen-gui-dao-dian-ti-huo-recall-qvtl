from copy import deepcopy

from bakeryhold.pastry_terms.service import inspect, materialize, run
from bakeryhold.runtime import instant


ROWS = [{'id': 'loaf',
  'sku': 'rye-set',
  'district': 'north',
  'terms': ['rye', 'loaf', 'loaf'],
  'servings': 3,
  'strength': 1},
 {'id': 'rolls',
  'sku': 'roll-tray',
  'district': 'north',
  'terms': ['loaf'],
  'servings': 4,
  'strength': 1},
 {'id': 'east',
  'sku': 'east-set',
  'district': 'east',
  'terms': ['rye', 'loaf'],
  'servings': 3,
  'strength': 10}]
UPSTREAM = {'bakery_intent': {'items': ['loaf', 'rye'],
                   'reasons': {},
                   'district': 'north',
                   'servings': 3,
                   'pickup': '2026-12-01T09:30:00.000000+00:00'}}
QUERY = {'query': 'bread rye',
 'district': 'north',
 'pickup': '2026-12-01T09:30:00Z',
 'servings': 3,
 'at': '2026-12-01T08:00:00Z'}
AT = instant(QUERY['at'])
EXPECTED = {'items': ['rye-set', 'roll-tray']}


def test_current_pastry_terms_decision_matches_reference():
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


def test_duplicate_tag_cannot_overcome_more_distinct_matches():
    rows, request, upstream = deepcopy((ROWS, QUERY, UPSTREAM))
    rows[1]["terms"] = ["loaf"] * 8
    decision = inspect(rows, request, upstream, AT)['decision']
    assert decision["items"] == ["rye-set", "roll-tray"]
