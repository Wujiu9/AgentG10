"""Acceptance runner tests; fixture traces are synthetic and never real LLM evidence."""
from datetime import date, timedelta
from pathlib import Path
from core import acceptance
from core.contracts import TripRequest, PlanningResponse, ValidationResult, ValidationIssue
from core.tracing import record

FIXTURES=Path(__file__).parent/'fixtures'


def sample():
    r=PlanningResponse.model_validate_json((FIXTURES/'planning_response_success.json').read_text(encoding='utf-8'))
    q=TripRequest.model_validate_json((FIXTURES/'trip_request.json').read_text(encoding='utf-8'))
    return r,q


def test_manifest():
    m=acceptance.load_cases(); assert len(m['cases'])==10 and len(m['revisions'])==2
    start=date(2030,1,1); base=acceptance.make_request(m['cases'][0],start)
    ids=set()
    for c in m['cases']+m['revisions']:
        assert c['id'] not in ids; ids.add(c['id'])
        q=acceptance.make_request(c,start,base if c.get('base') else None)
        assert q.start_date==start
    assert acceptance.make_request(m['revisions'][0],start,base).budget_twd==3500
    assert acceptance.make_request(m['revisions'][1],start,base).weather_override.date==start+timedelta(days=1)


def test_list_is_offline(monkeypatch,capsys):
    from core import facade,config
    def forbidden(*a,**kw): raise AssertionError('API not allowed')
    monkeypatch.setattr(facade,'plan_trip',forbidden); monkeypatch.setattr(config,'course_config',forbidden)
    assert acceptance.main(['--list'])==0
    assert 'A10' in capsys.readouterr().out


def test_fixture_not_real_trace():
    r,q=sample(); failures=acceptance.evaluate(r,q,'ok','mock')
    assert any('Data Researcher' in x for x in failures)
    assert any('Travel Planner' in x for x in failures)


def test_evaluation_with_synthetic_trace():
    r,q=sample()
    for agent in ('Travel Planner','Data Researcher'): record(r.trace,agent,'run','success','synthetic test')
    record(r.trace,'Travel Planner','delegate','success','synthetic test','research_trip')
    record(r.trace,'Data Researcher','tool_call','success','synthetic test','search_attractions')
    record(r.trace,'Validation','validate_plans','success','synthetic test')
    assert not acceptance.evaluate(r,q,'ok','mock')
    assert '資料模式不符' in acceptance.evaluate(r,q,'ok','live')


def test_budget_error_not_api_error():
    _,q=sample()
    r=PlanningResponse(request_id='test',status='error',error_code='AGENT_ERROR',message='synthetic',data_mode='mock',validation=ValidationResult(passed=False,issues=[ValidationIssue(code='AGENT_ERROR',severity='error',message='synthetic')],checks=[]))
    assert acceptance.evaluate(r,q,'budget_error','mock')
    r.error_code='NO_FEASIBLE_PLAN'; r.validation.issues[0].code='OVER_BUDGET'
    assert not acceptance.evaluate(r,q,'budget_error','mock')


def test_runner_saves_and_stops_on_error(tmp_path,monkeypatch):
    from core import config,facade
    from types import SimpleNamespace
    import json
    monkeypatch.setattr(config,'course_config',lambda:SimpleNamespace(model='synthetic',output_mode='text'))
    calls=[]
    def fake(q):
        calls.append(q)
        return PlanningResponse(request_id='test',status='error',error_code='AGENT_ERROR',message='synthetic',data_mode='mock',validation=ValidationResult(passed=False,issues=[ValidationIssue(code='AGENT_ERROR',severity='error',message='synthetic')],checks=[]))
    monkeypatch.setattr(facade,'plan_trip',fake)
    out=tmp_path/'result.json'
    assert acceptance.main(['--execute','--mode','mock','--case','A01','A02','--out',str(out)])==1
    data=json.loads(out.read_text(encoding='utf-8')); assert len(calls)==1 and data['not_run']==['A02'] and data['summary']['fail']==1
