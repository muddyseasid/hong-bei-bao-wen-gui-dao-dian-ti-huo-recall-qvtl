from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from bakeryhold.runtime import Conflict, Missing
from bakeryhold.workflow import fixture, open_store


REQUEST = {'query': 'bread rye', 'district': 'north', 'pickup': '2026-12-01T09:30:00Z',
           'servings': 6, 'at': '2026-12-01T08:00:00Z'}


def test_six_servings_now_yields_complete_split_and_whole_candidates(tmp_path):
    store = open_store(tmp_path / 'state.sqlite')
    decision = store.decide(REQUEST)
    result = decision['result']
    assert result['complete'] is True
    assert result['party'] == 6
    assert result['plans']
    for plan in result['plans']:
        assert plan['servings'] >= 6
        assert all(batch['units'] * batch['pack_servings'] == batch['servings'] for batch in plan['items'])
    assert result['pickup_quotes'] == result['plans'][0]['items']


def test_confirming_the_same_lot_twice_never_double_counts_and_keeps_prior_plan(tmp_path):
    store = open_store(tmp_path / 'state.sqlite')
    request = dict(REQUEST, servings=12)
    store.confirm('table-a', request, {'plan': 0})
    with pytest.raises(Conflict, match='already claimed'):
        store.confirm('table-b', request, {'plan': 0})
    assert store.party('table-a')['plan']['servings'] == 12


def test_switch_failure_leaves_the_previous_executable_plan_in_place(tmp_path):
    store = open_store(tmp_path / 'state.sqlite')
    store.confirm('table-a', REQUEST, {'plan': 0})
    before = store.party('table-a')['plan']
    case = fixture()['change']
    store.publish('shelf_availability', case['publication'])
    # At the later observation time the old candidates changed, so an unreachable
    # cabinet/store must not wipe the confirmed list.
    retained = store.switch('table-a', dict(REQUEST, at=case['after']), {'plan': 99})
    assert retained['retained'] is True
    assert retained['reason'] == 'no_executable_alternative'
    after = store.party('table-a')
    assert after['plan'] == before
    assert store.receipt(retained['receipt'])['plan'] == before


def test_concurrent_confirms_claim_one_cabinet_lot_only_once(tmp_path):
    store = open_store(tmp_path / 'state.sqlite')
    request = dict(REQUEST, servings=12)
    barrier = Barrier(2)

    def confirm(name):
        barrier.wait(timeout=5)
        try:
            return store.confirm(name, request, {'plan': 0})
        except Conflict:
            return 'conflict'

    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(confirm, ('table-a', 'table-b')))
    confirmed = [outcome for outcome in outcomes if outcome != 'conflict']
    assert len(confirmed) == 1
    winner = confirmed[0]
    party = store.party(winner['party'])
    assert party['plan'] == winner['plan']


def test_unknown_party_cannot_be_switched(tmp_path):
    store = open_store(tmp_path / 'state.sqlite')
    with pytest.raises(Missing):
        store.switch('ghost', REQUEST, {'plan': 0})
