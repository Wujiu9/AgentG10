"""Reproduce the V2 budget case with saved cache and scripted model outputs.
No course LLM, network, or UI interaction is used by these tests.
"""
from datetime import date
from types import SimpleNamespace
import pytest

from core import facade
from core.budget_revision import is_budget_only, recover_previous_budget
from core.contracts import PlanningResponse, ValidationIssue, ValidationResult
from core.planning import assemble, compare
from tests.test_offline_flow import request, simulate
from tests.test_feasibility import evidence
from tests.mocks import mock_tools
from tools.attractions import load_attractions_cache
from travel_agents.planner_agent import Draft
from validation import rules


def stop(aid, start, end):
    return dict(attraction_id='taipei_'+str(aid), start_time=start, end_time=end, activity='測試：原 AI 停留')


def baseline_draft():
    return Draft.model_validate({'summary':'V2 baseline reconstruction','options':[
        {'option_id':'economy','summary':'','days':[
            {'day_index':0,'stops':[stop(3676,'11:00','14:00'),stop(1980,'14:30','17:00')]},
            {'day_index':1,'stops':[stop(229,'10:00','13:00'),stop(2261,'14:00','16:00')]}]},
        {'option_id':'balanced','summary':'','days':[
            {'day_index':0,'stops':[stop(257,'10:00','12:30'),stop(3676,'13:30','16:00')]},
            {'day_index':1,'stops':[stop(2576,'10:00','13:00'),stop(1980,'14:00','16:00')]}]}]})


@pytest.fixture
def setup_case(monkeypatch):
    monkeypatch.setattr(rules,'_today_taipei',lambda:date(2026,12,7))
    q=request(start_date=date(2026,12,8),preferences=['美食','歷史','美食、歷史文化'])
    lower=q.model_copy(update={'budget_twd':2550})
    wanted={'taipei_'+str(i) for i in (3676,1980,229,2261,257,2576,3813)}
    e=evidence(*(a for a in load_attractions_cache() if a.id in wanted))
    plans=assemble(baseline_draft(),q,e)
    provisional=PlanningResponse(request_id='baseline',options=plans,comparison=compare(plans,''),
        validation=ValidationResult(passed=False,issues=[],checks=[]),status='partial',
        error_code='PENDING',message='test',data_mode='mock')
    v=rules.validate_plans(provisional,q)
    assert v.passed
    old=PlanningResponse(request_id='baseline',options=plans,comparison=compare(plans,''),
        validation=v,status='ok',data_mode='mock')
    tools=SimpleNamespace(search_attractions=lambda *args:list(e.attractions.values()),get_weather=mock_tools.get_weather)
    return SimpleNamespace(q=q,lower=lower,e=e,old=old,tools=tools)


def test_exact_v2_case_recovered_with_current_prices(setup_case):
    c=setup_case
    assert [p.total_cost_twd for p in c.old.options]==[1920,2780]
    d,changes=recover_previous_budget(c.old,c.q,c.lower,c.e)
    assert [p.total_cost_twd for p in assemble(d,c.lower,c.e)]==[1920,2520]
    assert [r['id'] for r in changes[1]['removed']]==['taipei_257','taipei_2576']
    assert d.options[0].days==baseline_draft().options[0].days
    assert [s.attraction_id for day in d.options[1].days for s in day.stops]==['taipei_3676','taipei_1980']
    assert d.options[1].days[0].stops[0].start_time=='13:30'


@pytest.mark.parametrize('updates',[{'party_size':3},{'preferences':['自然']},{'pace':'relaxed'},
                                  {'start_date':date(2026,12,9)}, {'budget_twd':5000}])
def test_not_pure_budget_changes_do_not_reuse_old_route(setup_case,updates):
    c=setup_case; q=c.lower.model_copy(update=updates)
    assert not is_budget_only(c.q,q,c.old)
    assert recover_previous_budget(c.old,c.q,q,c.e)==(None,[])


def test_missing_current_evidence_does_not_reuse_cached_old_price(setup_case):
    c=setup_case; del c.e.attractions['taipei_1980']
    assert recover_previous_budget(c.old,c.q,c.lower,c.e)==(None,[])


def test_changed_opening_hours_do_not_reuse_invalid_old_stop(setup_case):
    c=setup_case; a=c.e.attractions['taipei_3676']
    c.e.attractions[a.id]=a.model_copy(update={'opening_hours':'每日 17:00-19:00'})
    assert recover_previous_budget(c.old,c.q,c.lower,c.e)==(None,[])


def test_cumulative_cap_requires_at_least_one_stop_per_day(setup_case):
    c=setup_case; a=c.e.attractions['taipei_3676']
    # Two individually affordable tickets exceed the total balanced ticket cap.
    for aid in [a.id,'taipei_1980']:
        a=c.e.attractions[aid]
        c.e.attractions[aid]=a.model_copy(update={'admission':a.admission.model_copy(update={'amount_twd':10})})
    assert recover_previous_budget(c.old,c.q,c.lower,c.e)==(None,[])


def bad_draft():
    raw=baseline_draft().model_dump()
    raw['options'][0]['days'][1]['stops'][0]=stop(3813,'14:00','16:00')
    return raw


def test_mixed_errors_recover_after_two_model_attempts_and_revalidate(setup_case,simulate):
    c=setup_case; calls=simulate([bad_draft()],tools=c.tools,validator=rules)
    r=facade.revise_trip(c.old,c.lower,previous_request=c.q)
    assert len(calls)==2 and r.status=='ok' and r.validation.passed
    assert [p.total_cost_twd for p in r.options]==[1920,2520]
    assert r.revision.previous_request_id==c.old.request_id
    assert r.revision.changes[1].cost_delta_twd==-260
    assert [t.status for t in r.trace if t.action=='validate_plans']==['error','error','success']
    assert [t.status for t in r.trace if t.action=='recover_previous_budget']==['started','success']
    assert all(any('模型重新規劃未通過' in w for w in p.warnings) for p in r.options)


def test_recovery_does_not_bypass_final_validator(setup_case,simulate):
    c=setup_case
    def validate(candidate,req):
        v=rules.validate_plans(candidate,req)
        if v.passed:
            return ValidationResult(passed=False,issues=[ValidationIssue(code='OTHER_RULE',severity='error',message='test')],checks=v.checks)
        return v
    validator=SimpleNamespace(validate_request=rules.validate_request,validate_plans=validate)
    calls=simulate([bad_draft()],tools=c.tools,validator=validator)
    r=facade.revise_trip(c.old,c.lower,previous_request=c.q)
    assert r.status=='error' and not r.options and len(calls)==3
    assert [t.status for t in r.trace if t.action=='validate_plans']==['error']*4


def test_legacy_two_argument_revision_retains_behavior(setup_case,simulate):
    c=setup_case; calls=simulate([bad_draft()],tools=c.tools,validator=rules)
    r=facade.revise_trip(c.old,c.lower)
    assert r.status=='error' and len(calls)==3
    assert not any(t.action=='recover_previous_budget' for t in r.trace)
