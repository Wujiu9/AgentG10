"""Offline preflight regressions. No actual model or external API requests."""
import asyncio
import json
import sys
from datetime import timedelta
from types import SimpleNamespace

import pytest
from core import config, facade
from core.contracts import PriceItem, ToolError
from core.feasibility import assess_evidence, FeasibilityError
from travel_agents import planner_agent as planner
from travel_agents.tool_adapters import Evidence, MAX_TOOL_CALLS
from tests.mocks import mock_tools, mock_validation
from tests.test_offline_flow import request, draft


def stop(i, amount, indoor=False, unit='person'):
    a=mock_tools.search_attractions([],20)[i-1]
    price=PriceItem(category='admission', amount_twd=amount, unit=unit,
                    evidence='estimated' if amount is not None else 'unknown',note='test fixture')
    return a.model_copy(update={'indoor':indoor,'admission':price})


def evidence(*rows):
    e=Evidence(mock_tools,[])
    e.attractions={a.id:a for a in rows}
    return e


def rain_request(**changes):
    q=request(**changes)
    return request(**(changes | {'start_date':q.start_date,'weather_override':{'date':q.start_date+timedelta(days=q.days-1),'condition':'rain'}}))


def test_unknown_is_not_free_or_a_valid_candidate():
    e=evidence(stop(1,0),stop(2,None,True))
    r=assess_evidence(e,request())
    assert r['code']=='DATA_INSUFFICIENT' and r['known_price_count']==1 and r['known_indoor_count']==0
    assert r['minimum_group_admission_twd'] is None


def test_rain_requires_confirmed_indoor_and_distinct_stops():
    q=rain_request(); e=evidence(stop(1,0),stop(2,0),stop(3,None,True))
    assert assess_evidence(e,q)['code']=='DATA_INSUFFICIENT'
    e.attractions['mock_03']=stop(3,120,True,'group')
    r=assess_evidence(e,q)
    assert r['code'] is None and r['minimum_group_admission_twd']==120
    assert r['minimum_total_twd']=={'economy':2040,'balanced':2640}


def test_rain_minimum_does_not_double_count_cheapest_indoor():
    q=rain_request(); e=evidence(stop(1,0,True),stop(2,50))
    assert assess_evidence(e,q)['minimum_group_admission_twd']==100


def test_fixed_cost_budget_is_independent_of_candidate_count():
    r=assess_evidence(evidence(),request(budget_twd=2519))
    assert r['code']=='OVER_BUDGET' and r['budget_limits']['balanced']['fixed_cost_twd']==2520


def test_candidate_budget_boundary_and_no_global_claim():
    e=evidence(stop(1,50),stop(2,200,unit='group'))
    assert assess_evidence(e,request(budget_twd=2820))['code'] is None
    r=assess_evidence(e,request(budget_twd=2819))
    assert r['code']=='CANDIDATE_BUDGET_INSUFFICIENT' and r['minimum_group_admission_twd']==300


def test_supplement_recovers_without_model_or_duplicate_candidate_count():
    known=[stop(i,0,True) for i in range(7,13)]
    initial=[stop(i,None) for i in range(1,7)]
    queries=[]
    def search(prefs,limit):
        queries.append((prefs,limit)); return known
    e=evidence(*initial)
    e.tools=SimpleNamespace(search_attractions=search,get_weather=mock_tools.get_weather,
                            get_price_info=lambda _: [stop(1,None).admission])
    planner.preflight_evidence(e,request())
    assert queries==[(['一般遊覽'],40)]
    assert len(e.attractions)==12 and assess_evidence(e,request())['known_price_count']==6
    assert all(x.agent=='Research Coordinator' for x in e.trace)
    assert any(x.action=='feasibility_check' and x.status=='success' for x in e.trace)


def test_tool_budget_respected_with_many_unknowns():
    unknowns=[stop(i,None).model_copy(update={'id':f'unknown_{j}_{i}'}) for j in range(3) for i in range(1,21)]
    e=evidence(*unknowns[:40]); q=rain_request()
    e.tools=SimpleNamespace(search_attractions=lambda *args:unknowns[20:60],get_weather=mock_tools.get_weather,
                            get_price_info=lambda _: [stop(1,None).admission])
    with pytest.raises(FeasibilityError) as err: planner.preflight_evidence(e,q)
    assert err.value.code=='DATA_INSUFFICIENT' and e.calls<=MAX_TOOL_CALLS
    assert sum(x.action=='supplement_evidence' for x in e.trace)==2
    assert not any(x.action=='draft' for x in e.trace)


def test_live_tools_with_sparse_cache_block_without_network(monkeypatch,tmp_path):
    from tools import attractions, prices
    def unavailable(*args,**kwargs): raise ToolError('API_ERROR','offline fixture')
    monkeypatch.setattr(attractions,'_fetch_from_api',unavailable)
    # Pin the sparse data to a test fixture, not the teammate's evolving cache.
    rows=[stop(i,0 if i==1 else None).model_copy(update={'tags':['文化','歷史文化','美食']}) for i in range(1,7)]
    cache=tmp_path/'fixture.json'
    attractions.save_attractions_cache(rows,cache)
    def search(prefs,limit): return attractions.search_attractions(prefs,limit,cache_path=cache)
    q=request(preferences=['歷史文化','美食'])
    e=Evidence(SimpleNamespace(search_attractions=search,get_weather=mock_tools.get_weather,
                               get_price_info=prices.get_price_info),[])
    e.call('search_attractions',q.preferences,20)
    with pytest.raises(FeasibilityError) as err: planner.preflight_evidence(e,q)
    assert err.value.code=='DATA_INSUFFICIENT' and e.calls<=MAX_TOOL_CALLS
    report=[json.loads(x.message) for x in e.trace if x.action=='feasibility_check'][-1]
    assert report['known_price_count']<q.days


@pytest.mark.parametrize('low_budget, data_short, expected',[(True,False,'OVER_BUDGET'),(False,True,'DATA_INSUFFICIENT'),(False,False,None)])
def test_facade_real_control_path_with_scripted_sdk(monkeypatch,low_budget,data_short,expected):
    q=request(budget_twd=100 if low_budget else 5000)
    tools=SimpleNamespace(search_attractions=(lambda *args:[stop(1,0)]) if data_short else mock_tools.search_attractions,
                          get_weather=mock_tools.get_weather,get_price_info=mock_tools.get_price_info)
    monkeypatch.setenv('TRAVEL_DATA_MODE','mock')
    monkeypatch.setattr(facade,'_backend',lambda mode:(tools,mock_validation))
    monkeypatch.setattr(config,'course_config',lambda:SimpleNamespace(output_mode='text'))
    monkeypatch.setattr(config,'build_model',lambda settings:None)
    original=facade.build_planner; holder={}; calls=[]
    def build(model,e,req,cfg,output_mode):
        holder['e']=e
        return original(model,e,req,cfg,output_mode)
    monkeypatch.setattr(facade,'build_planner',build)
    monkeypatch.setattr(planner,'build_researcher',lambda *args:object())
    class Runner:
        @staticmethod
        async def run(agent,prompt,**kw):
            calls.append('research'); holder['e'].call('search_attractions',q.preferences,20)
            return SimpleNamespace(final_output='done')
        @staticmethod
        def run_sync(agent,prompt,**kw):
            if agent.tools:
                calls.append('delegate')
                return SimpleNamespace(final_output=asyncio.run(agent.tools[0]('research')))
            calls.append('draft'); return SimpleNamespace(final_output=draft())
    def factory(**kw): return SimpleNamespace(**kw)
    monkeypatch.setitem(sys.modules,'agents',SimpleNamespace(Agent=factory,ModelSettings=factory,RunConfig=factory,Runner=Runner,function_tool=lambda f:f))
    result=facade.plan_trip(q)
    assert result.error_code==expected
    if expected:
        assert result.status=='error' and not result.options and not result.validation.passed
        assert calls==['delegate','research'] and result.validation.issues[0].code==expected
        assert not any(x.action=='draft' for x in result.trace)
    else:
        assert result.status=='ok' and calls==['delegate','research','draft']
        assert any(x.action=='feasibility_check' and x.status=='success' for x in result.trace)
