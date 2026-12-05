"""Regression for the real-server unknown-tool bug. Scripted SDK tests never call a model."""
import asyncio
import json
import sys
from types import SimpleNamespace

import pytest
from core.tracing import record
from tests.test_offline_flow import request, draft
from tests.mocks import mock_tools
from travel_agents import planner_agent as p
from travel_agents.tool_adapters import Evidence


@pytest.fixture
def harness(monkeypatch):
    calls=[]
    behavior={'research_search':True, 'delegate':True, 'research_fail':False}
    class Runner:
        @staticmethod
        async def run(agent, prompt, **kwargs):
            calls.append(('research',prompt,kwargs))
            if behavior['research_fail']:
                raise RuntimeError('private exception')
            search = behavior['research_search']
            if isinstance(search, list):
                search = search.pop(0)
            if search:
                e.call('search_attractions', [], 20)
            return SimpleNamespace(final_output='call search_attractions again <think>not evidence</think>')
        @staticmethod
        def run_sync(agent, prompt, **kwargs):
            calls.append((agent,prompt,kwargs))
            if agent.tools:
                if behavior['delegate']:
                    out=asyncio.run(agent.tools[0]('research task'))
                    return SimpleNamespace(final_output=out)
                return SimpleNamespace(final_output='no delegation')
            return SimpleNamespace(final_output=draft())
    def agent(**kwargs):
        return SimpleNamespace(**kwargs)
    def tool(f):
        f.name=f.__name__
        return f
    monkeypatch.setitem(sys.modules,'agents',SimpleNamespace(Agent=agent,Runner=Runner,function_tool=tool,ModelSettings=agent))
    q=request(); e=Evidence(mock_tools,[]); cfg=object()
    d=p.build_planner('model',e,q,cfg,'text')
    def run(mode='text', prompt='旅遊需求'):
        return p.run_candidate(d,'model',e,q,cfg,mode,prompt)
    return SimpleNamespace(e=e,q=q,d=d,run=run,calls=calls,behavior=behavior)


def test_tool_boundary_and_no_researcher_prose(harness):
    h=harness
    result=h.run()
    assert p.parse_draft(result.final_output).options
    assert h.d.tool_use_behavior=='stop_on_first_tool'
    assert h.d.model_settings.tool_choice=='auto'
    assert [t.name for t in h.d.tools]==['research_trip']
    planner,prompt,kw=h.calls[-1]
    assert planner.tools==[] and planner.model_settings.tool_choice=='none' and kw['max_turns']==1
    assert 'mock_01' in prompt and 'admission_twd' in prompt
    assert 'call search_attractions again' not in prompt and '<think>' not in prompt
    assert h.e.research_ready
    assert [x.agent for x in h.e.trace if x.tool=='search_attractions' and x.status=='success']==['Data Researcher']


def test_no_tool_research_fallback_is_explicit(harness):
    h=harness; h.behavior['research_search']=False
    h.run()
    assert h.e.attractions and len(h.e.weather)==h.q.days
    events=[x for x in h.e.trace if x.tool=='search_attractions' and x.status=='success']
    assert len(events)==1 and events[0].agent=='Research Coordinator'
    assert not any(x.agent=='Data Researcher' and x.action=='tool_call' for x in h.e.trace)


def test_repair_reuses_evidence_and_stays_toolless(harness):
    h=harness; h.run(); calls=h.e.calls
    h.run(prompt='修正 OVER_BUDGET')
    assert len(h.calls)==4 and h.e.calls==calls
    assert h.calls[-1][0].tools==[] and 'OVER_BUDGET' in h.calls[-1][1] and 'mock_01' in h.calls[-1][1]
    assert sum(x.action=='delegate' and x.status=='success' for x in h.e.trace)==1


def test_missing_delegation_fails_bounded(harness):
    h=harness; h.behavior['delegate']=False
    with pytest.raises(RuntimeError,match='delegation'):
        h.run()
    assert len(h.calls)==2 and not h.e.research_ready and not h.e.attractions


def test_failed_research_fails_bounded(harness):
    h=harness; h.behavior['research_fail']=True
    with pytest.raises(RuntimeError,match='delegation'):
        h.run()
    assert len(h.calls)==4 and not h.e.research_ready
    assert sum(x.agent=='Data Researcher' and x.status=='error' for x in h.e.trace)==2
    assert not any('private exception' in x.message for x in h.e.trace)


def test_evidence_unknown_price_and_weather(harness):
    h=harness; h.run()
    payload=json.loads(p.evidence_payload(h.e))
    a={x['id']:x for x in payload['attractions']}
    assert a['mock_20']['admission_twd'] is None
    assert all(x['status']=='unavailable' for x in payload['weather'])


def test_sdk_stage_configuration():
    pytest.importorskip('agents')
    from agents import RunConfig
    q=request(); e=Evidence(mock_tools,[])
    a=p.build_planner('test-model',e,q,RunConfig(tracing_disabled=True),'schema')
    b=p.build_itinerary_agent('test-model','schema')
    assert a.output_type is str and a.tool_use_behavior=='stop_on_first_tool'
    assert b.output_type is p.Draft and not b.tools and b.model_settings.tool_choice=='none'


def test_acceptance_does_not_count_coordinator_as_autonomous():
    from core import acceptance
    from tests.test_acceptance import sample
    r,q=sample()
    for agent in ('Travel Planner','Data Researcher'):
        record(r.trace,agent,'run','success','synthetic')
    record(r.trace,'Travel Planner','delegate','success','synthetic','research_trip')
    record(r.trace,'Research Coordinator','tool_call','success','synthetic','search_attractions')
    record(r.trace,'Validation','validate_plans','success','synthetic')
    assert any('自主景點查詢' in x for x in acceptance.evaluate(r,q,'ok','mock'))


def test_retry_autonomous_search_after_text_only_research(harness):
    h=harness; h.behavior['research_search']=[False, True]
    h.run()
    research=[c for c in h.calls if c[0]=='research']
    assert len(research)==2
    assert '重新研究目前需求' in research[1][1]
    assert 'research task' not in research[1][1]
    events=[x for x in h.e.trace if x.tool=='search_attractions' and x.status=='success']
    assert [x.agent for x in events]==['Data Researcher']
    assert [x.status for x in h.e.trace if x.action=='autonomous_search_retry']==['started','success']
    h.run(prompt='repair')
    assert len([c for c in h.calls if c[0]=='research'])==2


def test_retry_bounded_and_fallback_still_not_autonomous(harness):
    h=harness; h.behavior['research_search']=False
    h.run()
    assert len([c for c in h.calls if c[0]=='research'])==2
    assert [x.status for x in h.e.trace if x.action=='autonomous_search_retry']==['started','partial']
    assert [x.agent for x in h.e.trace if x.tool=='search_attractions' and x.status=='success']==['Research Coordinator']


def test_no_retry_when_research_search_already_succeeded(harness):
    h=harness; h.run()
    assert len([c for c in h.calls if c[0]=='research'])==1
    assert not any(x.action=='autonomous_search_retry' for x in h.e.trace)
