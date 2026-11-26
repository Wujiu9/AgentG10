"""Exact budget feedback and saved-baseline regression; no model calls."""
import json
from datetime import timedelta
from types import SimpleNamespace
from core import acceptance, config, facade
from core.planning import budget_limits, budget_feedback, assemble
from travel_agents.planner_agent import Draft, evidence_payload
from travel_agents.tool_adapters import Evidence
from tests.mocks import mock_tools
from tests.test_offline_flow import request, draft, simulate
from core.tracing import record


def six_stop_draft():
    raw=draft(a=('mock_01','mock_05'),b=('mock_09','mock_14'))
    for opt,extras in zip(raw['options'],[('mock_02','mock_06'),('mock_10','mock_18')]):
        for day,extra in zip(opt['days'],extras):
            day['stops'].append(dict(attraction_id=extra,start_time='13:00',end_time='15:00',activity='美食'))
    for day,extra in zip(raw['options'][1]['days'],('mock_13','mock_17')):
        day['stops'].append(dict(attraction_id=extra,start_time='16:00',end_time='18:00',activity='文化'))
    return raw


def test_exact_r01_limits_and_group_prices():
    q=request(budget_twd=3500); e=Evidence(mock_tools,[]); e.call('search_attractions',[],20)
    assert budget_limits(q)=={'economy':{'fixed_cost_twd':1920,'admission_cap_twd':1580},'balanced':{'fixed_cost_twd':2520,'admission_cap_twd':980}}
    payload=json.loads(evidence_payload(e,q)); prices={a['id']:a['group_admission_twd'] for a in payload['attractions']}
    assert prices['mock_09']==300 and prices['mock_01']==0 and prices['mock_20'] is None
    assert payload['budget_limits']==budget_limits(q)


def test_r01_feedback_matches_python_totals():
    q=request(budget_twd=3500); e=Evidence(mock_tools,[]); e.call('search_attractions',[],20)
    plans=assemble(Draft.model_validate(six_stop_draft()),q,e)
    assert [p.total_cost_twd for p in plans]==[1920,3920]
    repair=budget_feedback(plans,q)
    assert len(repair)==1 and repair[0]['option_id']=='balanced'
    assert repair[0]['minimum_reduction_twd']==420 and repair[0]['admission_cap_twd']==980
    assert sum(s['group_admission_twd'] for s in repair[0]['stops'])==1400


def test_retry_has_exact_feedback_for_initial_plan(simulate):
    q=request(budget_twd=3500)
    cheap=six_stop_draft(); cheap['options'][1]['days'][0]['stops'].pop(); cheap['options'][1]['days'][1]['stops'].pop()
    calls=simulate([six_stop_draft(),cheap]); r=facade.plan_trip(q)
    assert r.status=='ok' and r.revision is None
    assert r.options[1].total_cost_twd==3470
    assert '"minimum_reduction_twd":420' in calls[1] and '"admission_cap_twd":980' in calls[1]


def test_saved_baseline_only_executes_revision(tmp_path,monkeypatch,simulate):
    q=acceptance.make_request(acceptance.load_cases()['cases'][0],request().start_date)
    simulate([six_stop_draft()]); old=facade.plan_trip(q)
    record(old.trace,'Travel Planner','delegate','success',tool='research_trip')
    # Preserve a synthetically valid trace for the offline runner test.
    base=tmp_path/'base.json'; base.write_text(json.dumps({'model':'test','output_mode':'text','data_mode':'mock','model_execution':'real_course_api','results':[{'id':'A01','result':'pass','request':q.model_dump(mode='json'),'response':old.model_dump(mode='json'),'elapsed_seconds':1}]}))
    monkeypatch.setattr(config,'course_config',lambda:SimpleNamespace(model='test',output_mode='text'))
    calls=[]
    def execute(case,req,mode,previous):
        calls.append((case['id'],req,previous)); return {'id':case['id'],'result':'pass','response_status':'ok'},None
    monkeypatch.setattr(acceptance,'execute_case',execute)
    out=tmp_path/'result.json'
    assert acceptance.main(['--execute','--mode','mock','--case','R01','--baseline-report',str(base),'--out',str(out)])==0
    assert len(calls)==1 and calls[0][1].budget_twd==3500 and calls[0][2].request_id==old.request_id
    report=json.loads(out.read_text(encoding='utf-8')); assert report['selected_cases']==['R01'] and report['summary']['pass']==1
    assert report['reused_baselines']['cases']['A01']['request_id']==old.request_id


def test_fixed_costs_odd_party_walking_and_group_ticket():
    from core.contracts import PriceItem
    from core.planning import group_admission
    q=request(days=3,party_size=3,transport_mode='walking',budget_twd=8000)
    assert budget_limits(q)['balanced']=={'fixed_cost_twd':6350,'admission_cap_twd':1650}
    p=PriceItem(category='admission',amount_twd=120,unit='group',evidence='estimated',note='測試估算')
    assert group_admission(p,q)==120
    assert group_admission(p.model_copy(update={'unit':'person'}),q)==360


def test_saved_baseline_rejects_wrong_model(tmp_path,monkeypatch):
    import pytest
    monkeypatch.setattr(config,'course_config',lambda:SimpleNamespace(model='test',output_mode='text'))
    base=tmp_path/'base.json'; base.write_text(json.dumps({'model':'other','output_mode':'text','data_mode':'mock','model_execution':'real_course_api'}))
    out=tmp_path/'out.json'
    monkeypatch.setattr(acceptance,'execute_case',lambda *a: pytest.fail('must not execute'))
    with pytest.raises(SystemExit) as err:
        acceptance.main(['--execute','--mode','mock','--case','R01','--baseline-report',str(base),'--out',str(out)])
    assert err.value.code==2 and not out.exists()
