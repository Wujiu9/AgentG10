"""Price evidence reconciliation regressions. No network or real model calls."""
import json
from types import SimpleNamespace
import pytest
from core.contracts import PriceItem
from core.planning import admission_price, assemble
from travel_agents.planner_agent import Draft, evidence_payload
from travel_agents.tool_adapters import Evidence
from tests.mocks import mock_tools
from tests.test_offline_flow import request, draft


def verified(amount=30, unit='person'):
    return PriceItem(category='admission', amount_twd=amount, unit=unit,
                     evidence='verified', source_url='https://example.invalid/test-ticket',
                     checked_at=mock_tools.STAMP, note='synthetic verified fixture')


def unknown():
    return PriceItem(category='admission', amount_twd=None, unit='person', evidence='unknown')


def estimated():
    return PriceItem(category='admission', amount_twd=5, unit='person', evidence='estimated', note='synthetic estimate')


def attraction(price):
    return mock_tools.search_attractions([], 20)[0].model_copy(update={'admission':price})


@pytest.mark.parametrize('queried', [[unknown()], [], [estimated()]])
def test_verified_price_survives_inconclusive_lookup(queried):
    a=attraction(verified()); e=SimpleNamespace(prices={a.id:queried})
    assert admission_price(e,a)==a.admission


def test_verified_free_remains_free():
    a=attraction(verified(0)); e=SimpleNamespace(prices={a.id:[unknown()]})
    assert admission_price(e,a)==a.admission


def test_verified_lookup_takes_precedence_over_cached_price():
    a=attraction(verified()); p=verified(40, 'group'); e=SimpleNamespace(prices={a.id:[p]})
    assert admission_price(e,a)==p


@pytest.mark.parametrize('cached', [None, unknown(), estimated()])
def test_unknown_lookup_does_not_invent_price(cached):
    a=attraction(cached); e=SimpleNamespace(prices={a.id:[unknown()]})
    assert admission_price(e,a).amount_twd is None


@pytest.mark.parametrize('queried', [[verified(),verified(50)], [verified(30,'night')]])
def test_ambiguous_lookup_stays_unknown(queried):
    a=attraction(verified()); e=SimpleNamespace(prices={a.id:queried})
    assert admission_price(e,a).amount_twd is None


def test_resolved_price_consistent_in_payload_and_cost_line():
    a=attraction(verified()); q=request()
    tools=SimpleNamespace(search_attractions=lambda *args:[a,*mock_tools.search_attractions([],20)[1:]],
                          get_price_info=lambda *args:[unknown()])
    e=Evidence(tools,[]); e.call('search_attractions',[],20); e.call('get_price_info',a.id)
    assert e.prices[a.id][0].amount_twd is None  # raw tool response remains auditable
    row=next(x for x in json.loads(evidence_payload(e,q))['attractions'] if x['id']==a.id)
    assert row['admission_twd']==30 and row['group_admission_twd']==60
    plans=assemble(Draft.model_validate(draft()),q,e)
    line=next(c for c in plans[0].cost_items if c.id in plans[0].days[0].stops[0].cost_refs)
    assert line.price==a.admission and line.subtotal_twd==60
    assert plans[0].total_cost_twd==1980
