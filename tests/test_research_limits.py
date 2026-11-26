"""Regression of the live A01 research exhaustion; no model/network calls."""
from datetime import timedelta
import sys
from types import SimpleNamespace

import pytest
from tests.mocks import mock_tools
from tests.test_offline_flow import request
from travel_agents.tool_adapters import Evidence
from travel_agents.research_agent import (
    build_researcher, research_stop_reason, MAX_RESEARCH_TURNS, MAX_RESEARCH_TOOL_ROUNDS,
)
from travel_agents.planner_agent import complete_evidence


def fixture_evidence():
    return Evidence(mock_tools, []), request()


def test_stop_after_search_and_two_weather_calls():
    e, q = fixture_evidence()
    e.call('search_attractions', q.preferences, 20)
    assert research_stop_reason(e, q, 1) is None
    e.call('get_weather', q.start_date, '臺北市')
    assert research_stop_reason(e, q, 2) is None
    e.call('get_weather', q.start_date + timedelta(days=1), '臺北市')
    assert research_stop_reason(e, q, 3) == 'EVIDENCE_READY'
    # Unavailable forecast was queried; unknown ticket is not fabricated.
    assert all(w.status == 'unavailable' for w in e.weather.values())
    assert e.attractions['mock_20'].admission.amount_twd is None


def test_repeat_price_or_invalid_tool_turns_are_bounded():
    e, q = fixture_evidence()
    e.call('search_attractions', q.preferences, 20)
    for n in range(1, MAX_RESEARCH_TOOL_ROUNDS):
        e.call('get_price_info', 'mock_01')
        assert research_stop_reason(e, q, n) is None
    assert research_stop_reason(e, q, MAX_RESEARCH_TOOL_ROUNDS) == 'RESEARCH_TOOL_ROUND_LIMIT'
    assert MAX_RESEARCH_TOOL_ROUNDS < MAX_RESEARCH_TURNS


def test_coordinator_completion_preserves_tool_provenance():
    e, q = fixture_evidence()
    e.call('search_attractions', q.preferences, 20)
    complete_evidence(e, q)
    assert len(e.weather) == q.days
    assert e.prices['mock_20'][0].amount_twd is None
    assert {x.agent for x in e.trace if x.tool == 'get_weather'} == {'Research Coordinator'}
    assert {x.agent for x in e.trace if x.tool == 'search_attractions'} == {'Data Researcher'}


@pytest.fixture
def fake_sdk(monkeypatch):
    def factory(**kwargs): return SimpleNamespace(**kwargs)
    monkeypatch.setitem(sys.modules, 'agents', SimpleNamespace(Agent=factory, ModelSettings=factory, function_tool=lambda f:f))
    monkeypatch.setitem(sys.modules, 'agents.agent', SimpleNamespace(ToolsToFinalOutputResult=factory))


def test_callback_ends_live_log_sequence_before_price_loop(fake_sdk):
    e, q = fixture_evidence()
    a = build_researcher('test', e, q)
    assert a.model_settings.tool_choice == 'auto'
    cb = a.tool_use_behavior
    e.call('search_attractions', q.preferences, 20)
    assert not cb(None, [object()]).is_final_output
    e.call('get_weather', q.start_date, '臺北市')
    assert not cb(None, [object()]).is_final_output
    e.call('get_weather', q.start_date + timedelta(days=1), '臺北市')
    result = cb(None, [object()])
    assert result.is_final_output and result.final_output == 'EVIDENCE_READY'
    assert e.trace[-1].agent == 'Research Coordinator' and e.trace[-1].action == 'research_stop'
    assert e.calls == 3


def test_callback_counts_failed_or_invalid_results_and_is_fresh(fake_sdk):
    e, q = fixture_evidence()
    a = build_researcher('test', e, q)
    for _ in range(MAX_RESEARCH_TOOL_ROUNDS - 1):
        assert not a.tool_use_behavior(None, [object()]).is_final_output
    r = a.tool_use_behavior(None, [object()])
    assert r.is_final_output and r.final_output == 'RESEARCH_TOOL_ROUND_LIMIT'
    assert e.trace[-1].status == 'partial' and not e.attractions
    b = build_researcher('test', e, q)
    assert not b.tool_use_behavior(None, [object()]).is_final_output


def test_sdk_callback_type():
    pytest.importorskip('agents')
    from agents.agent import ToolsToFinalOutputResult
    e, q = fixture_evidence()
    a = build_researcher('test-model', e, q)
    assert callable(a.tool_use_behavior) and a.output_type is str
    r = a.tool_use_behavior(None, [])
    assert isinstance(r, ToolsToFinalOutputResult) and not r.is_final_output


def test_bounded_research_reaches_independent_planner(monkeypatch, fake_sdk):
    import asyncio
    from travel_agents.planner_agent import build_planner, run_candidate
    from tests.test_offline_flow import draft
    e, q = fixture_evidence()
    seen = []

    class Runner:
        @staticmethod
        async def run(agent, prompt, **kwargs):
            assert kwargs['max_turns'] == MAX_RESEARCH_TURNS
            e.call('search_attractions', q.preferences, 20)
            assert not agent.tool_use_behavior(None, [object()]).is_final_output
            # Simulate a model repeatedly requesting unnecessary known prices.
            for _ in range(MAX_RESEARCH_TOOL_ROUNDS - 1):
                e.call('get_price_info', 'mock_01')
                result = agent.tool_use_behavior(None, [object()])
                if result.is_final_output:
                    seen.append(result.final_output)
                    return SimpleNamespace(final_output=result.final_output)
            raise AssertionError('Researcher should stop before exhausting SDK turns')

        @staticmethod
        def run_sync(agent, prompt, **kwargs):
            if agent.tools:
                return SimpleNamespace(final_output=asyncio.run(agent.tools[0]('research')))
            assert agent.model_settings.tool_choice == 'none'
            assert 'mock_01' in prompt
            seen.append('DRAFT')
            return SimpleNamespace(final_output=draft())

    monkeypatch.setattr(sys.modules['agents'], 'Runner', Runner, raising=False)
    delegator = build_planner('test', e, q, object(), 'text')
    result = run_candidate(delegator, 'test', e, q, object(), 'text', 'trip')
    assert result.final_output == draft()
    assert seen == ['RESEARCH_TOOL_ROUND_LIMIT', 'DRAFT']
    assert len(e.weather) == q.days and e.research_ready
    assert any(x.agent == 'Travel Planner' and x.action == 'delegate' and x.status == 'success' for x in e.trace)
    assert any(x.agent == 'Data Researcher' and x.tool == 'search_attractions' and x.status == 'success' for x in e.trace)
