"""Offline regressions for R02: no network, no actual model inference."""
import json
from datetime import timedelta
from types import SimpleNamespace

from core import facade
from core.contracts import WeatherInfo
from core.planning import prune_ineligible_rain_revision
from tests.mocks import mock_tools
from tests.test_offline_flow import request, draft, simulate
from travel_agents import planner_agent as planner
from travel_agents.tool_adapters import Evidence
from validation import rules


def rainy(q):
    return q.model_copy(update={'weather_override': request(
        start_date=q.start_date,
        weather_override={'date':q.start_date+timedelta(days=1),'condition':'rain'}
    ).weather_override})


def evidence(q):
    e=Evidence(mock_tools,[])
    e.call('search_attractions',[],20)
    e.attractions['mock_18']=e.attractions['mock_18'].model_copy(update={'indoor':None})
    return e


def add_stop(raw, opt, day, aid):
    raw['options'][opt]['days'][day]['stops'].append(
        dict(attraction_id=aid,start_time='13:00',end_time='14:00',activity='test'))


def test_selectable_payload_filters_prices_and_day_specific_indoor():
    q=rainy(request()); e=evidence(q)
    e.weather[q.weather_override.date]=WeatherInfo(date=q.weather_override.date,condition=None,status='unavailable')
    data=json.loads(planner.evidence_payload(e,q,selectable_only=True))
    ids={a['id'] for a in data['attractions']}
    assert 'mock_20' not in ids
    assert 'mock_01' in data['allowed_ids_by_day']['0']
    assert 'mock_01' not in data['allowed_ids_by_day']['1']
    assert 'mock_18' not in data['allowed_ids_by_day']['1']
    assert 'mock_02' in data['allowed_ids_by_day']['1']
    assert data['weather']==[{'date':str(q.weather_override.date),'condition':'rain','status':'scenario'}]
    assert e.weather[q.weather_override.date].status=='unavailable'
    assert 'mock_20' in e.attractions


def test_normal_payload_all_days_same_known_candidates():
    q=request(); data=json.loads(planner.evidence_payload(evidence(q),q,selectable_only=True))
    assert data['allowed_ids_by_day']['0']==data['allowed_ids_by_day']['1']
    assert 'mock_20' not in data['allowed_ids_by_day']['0']


def test_prune_unknown_and_outdoor_preserves_valid_stops():
    q=rainy(request()); e=evidence(q)
    raw=draft(a=('mock_01','mock_02'),b=('mock_09','mock_10'))
    add_stop(raw,0,1,'mock_20'); add_stop(raw,1,1,'mock_18')
    original=planner.Draft.model_validate(raw)
    cleaned,changes=prune_ineligible_rain_revision(original,q,e)
    assert cleaned.options[0].days[1].stops==original.options[0].days[1].stops[:1]
    assert cleaned.options[1].days[1].stops==original.options[1].days[1].stops[:1]
    assert len(original.options[0].days[1].stops)==2
    assert changes[0]['reasons']==['UNKNOWN_PRICE']
    assert changes[1]['reasons']==['RAIN_OUTDOOR']


def test_prune_refuses_to_empty_day():
    q=rainy(request()); e=evidence(q)
    raw=planner.Draft.model_validate(draft())
    assert prune_ineligible_rain_revision(raw,q,e)==(None,[])
    assert len(raw.options[0].days[1].stops)==1


def test_revision_prunes_optional_invalid_stops_and_revalidates(simulate):
    q=request()
    simulate([draft()]); old=facade.plan_trip(q)
    raw=draft(a=('mock_01','mock_02'),b=('mock_09','mock_10'))
    add_stop(raw,0,1,'mock_20'); add_stop(raw,1,1,'mock_03')
    calls=simulate([raw],validator=rules)
    result=facade.revise_trip(old,rainy(q))
    assert result.status=='ok' and result.revision.previous_request_id==old.request_id
    assert len(calls)==1
    assert all(p.days[1].weather.status=='scenario' and len(p.days[1].stops)==1 for p in result.options)
    assert all(p.days[1].stops[0].attraction.indoor is True for p in result.options)
    assert all(any('程式移除' in w for w in p.warnings) for p in result.options)
    validations=[t.status for t in result.trace if t.action=='validate_plans']
    assert validations==['error','success']
    assert any(t.action=='prune_ineligible_stops' and t.status=='success' for t in result.trace)


def test_revision_retries_if_day_would_be_empty(simulate):
    q=request()
    simulate([draft()]); old=facade.plan_trip(q)
    calls=simulate([draft(),draft(a=('mock_01','mock_02'),b=('mock_09','mock_10'))])
    result=facade.revise_trip(old,rainy(q))
    assert result.status=='ok' and len(calls)==2
    assert '模擬雨天不合格停留' in calls[1]
    assert '"id": "mock_03"' in calls[1]
    assert not any(t.action=='prune_ineligible_stops' for t in result.trace)


def test_unrelated_errors_do_not_trigger_pruning(simulate):
    q=request()
    simulate([draft()]); old=facade.plan_trip(q)
    raw=draft(a=('mock_01','mock_02'),b=('mock_09','mock_10'))
    add_stop(raw,0,1,'mock_20')
    raw['options'][0]['days'][1]['stops'][1]['start_time']='09:30'
    calls=simulate([raw,draft(a=('mock_01','mock_02'),b=('mock_09','mock_10'))])
    result=facade.revise_trip(old,rainy(q))
    assert result.status=='ok' and len(calls)==2
    assert not any(t.action=='prune_ineligible_stops' for t in result.trace)
