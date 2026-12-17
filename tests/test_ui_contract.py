"""Regression tests for the UI's use of public PlanningResponse contracts."""
import json
from pathlib import Path

import pytest
from core.contracts import PriceItem, TraceEvent, PlanningResponse
from UI import UI as ui

FIXTURES = Path(__file__).parent / 'fixtures'


@pytest.mark.parametrize('amount', [0, 250])
def test_price_uses_contract_amount_and_checked_at(amount):
    price = PriceItem(category='admission', amount_twd=amount, unit='person',
                      evidence='verified', source_url='https://example.org/tickets',
                      checked_at='2026-12-04T12:00:00+08:00')
    raw = price.model_dump(mode='json')
    details = ui._extract_price_details({'price': raw}, {'fetched_at': 'wrong'})
    assert details == {'numeric_price': amount, 'evidence': 'verified',
                       'source': raw['source_url'], 'fetched_at': raw['checked_at'],
                       'note': '', 'unit': 'person'}


def test_unknown_price_does_not_inherit_other_evidence():
    price = PriceItem(category='admission', amount_twd=None, unit='person', evidence='unknown')
    details = ui._extract_price_details({'price': price.model_dump(mode='json')},
                                       {'source': 'wrong', 'fetched_at': 'wrong', 'evidence': 'verified'})
    assert details['numeric_price'] is None and details['evidence'] == 'unknown'
    assert details['source'] is None and details['fetched_at'] is None


def test_trace_counts_events_and_attempts_separately():
    events = [TraceEvent(timestamp='2026-12-04T12:00:00Z', agent='Researcher',
                         action=action, tool=tool, status=status).model_dump(mode='json')
              for action, tool, status in [
                  ('tool_call', 'get_weather', 'started'), ('tool_call', 'get_weather', 'success'),
                  ('tool_call', 'get_weather', 'started'), ('tool_call', 'get_weather', 'error'),
                  ('delegate', 'research_trip', 'started'), ('delegate', 'research_trip', 'success'),
                  ('check', None, 'partial')]]
    assert ui._trace_counts(events) == dict(success=2, error=1, partial=1, started=3,
                                           unknown=0, tool_calls=2, delegations=1)


def version(id_, parent=None):
    return {'response_dict': {'request_id': id_, 'revision': {'previous_request_id': parent} if parent else None},
            'request_dict': {'budget_twd': 5000}}


def test_revision_branch_uses_parent_not_adjacent():
    initial, budget, rain = version('v0'), version('v1', 'v0'), version('v2', 'v0')
    assert ui._find_revision_base([initial, budget, rain], rain) is initial


def test_evicted_revision_base_uses_matching_snapshot_only():
    initial, budget, rain = version('v0'), version('v1', 'v0'), version('v2', 'v1')
    assert ui._find_revision_base([initial, rain], rain) is None
    rain['revision_base'] = initial
    assert ui._find_revision_base([initial, rain], rain) is None
    rain['revision_base'] = budget
    assert ui._find_revision_base([initial, rain], rain) is budget


@pytest.mark.parametrize('weather,expected', [
    ({'status': 'scenario', 'condition': 'rain'}, '模擬雨天'),
    ({'status': 'forecast', 'precipitation_probability': 0}, '天氣預報（降雨機率 0%）'),
    ({'status': 'unavailable'}, '天氣資料未取得'),
])
def test_weather_labels(weather, expected):
    assert ui._weather_label(weather) == expected


def test_map_uses_contract_coordinates_and_stop_order(monkeypatch):
    raw = json.loads((FIXTURES / 'planning_response_success.json').read_text(encoding='utf-8'))
    # Mock fixture has no coordinates; supply distinct synthetic coordinates for map testing.
    for d, day in enumerate(raw['options'][0]['days']):
        for i, stop in enumerate(day['stops']):
            stop['attraction'].update(latitude=25.01 + d * 0.01 + i * 0.001,
                                      longitude=121.50 + d * 0.01 + i * 0.001)
    option = PlanningResponse.model_validate(raw).model_dump(mode='json')['options'][0]
    figures = []
    monkeypatch.setattr(ui.st, 'plotly_chart', lambda fig, **kw: figures.append(fig), raising=False)
    monkeypatch.setattr(ui.st, 'caption', lambda *a, **kw: None, raising=False)
    monkeypatch.setattr(ui.st, 'info', lambda *a, **kw: None, raising=False)
    ui.render_geographic_map(option)
    assert figures
    expected = [[(s['attraction']['latitude'], s['attraction']['longitude']) for s in day['stops']
                 if s['attraction']['latitude'] is not None and s['attraction']['longitude'] is not None]
                for day in option['days']]
    assert [list(zip(trace.lat, trace.lon)) for trace in figures[0].data] == [coords for coords in expected if coords]
