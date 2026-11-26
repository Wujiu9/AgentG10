"""Budget-only deterministic repair tests; scripted model, no network."""
import json
from types import SimpleNamespace
from core import facade
from core.contracts import ValidationIssue, ValidationResult
from core.planning import assemble, trim_optional_stops
from travel_agents.planner_agent import Draft
from travel_agents.tool_adapters import Evidence
from tests.mocks import mock_tools, mock_validation
from tests.test_offline_flow import request, draft, simulate
from tests.test_budget_guidance import six_stop_draft

def evidence():
    e=Evidence(mock_tools,[])
    e.call('search_attractions',[],20)
    return e

def test_repair_removes_costly_optional_stops_and_keeps_schedule():
    q=request(budget_twd=3500); e=evidence()
    d=Draft.model_validate(six_stop_draft())
    before=d.model_dump()
    p=assemble(d,q,e)
    fixed,changes=trim_optional_stops(d,p,q,e)
    assert d.model_dump()==before and fixed.options[0]==d.options[0]
    new=assemble(fixed,q,e)
    assert new[1].total_cost_twd==3320
    assert changes[0]['before_twd']==3920 and changes[0]['after_twd']==3320
    for day in fixed.options[1].days:
        assert day.stops and all(s in d.options[1].days[day.day_index].stops for s in day.stops)

def test_revision_repaired_after_one_model_draft(simulate):
    q=request(); simulate([six_stop_draft()]); old=facade.plan_trip(q)
    calls=simulate([six_stop_draft()])
    r=facade.revise_trip(old,q.model_copy(update={'budget_twd':3500}))
    assert r.status=='ok' and len(calls)==1 and r.validation.passed
    assert r.revision.previous_request_id==old.request_id
    assert r.options[0].total_cost_twd==1920 and r.options[1].total_cost_twd==3320
    assert r.revision.changes[1].cost_delta_twd==-600
    assert any('程式移除' in w for w in r.options[1].warnings)
    checks=[x.status for x in r.trace if x.action=='validate_plans']
    assert checks==['error','success']
    events=[x for x in r.trace if x.action=='trim_optional_stops']
    assert [x.status for x in events]==['started','success']
    assert all(x.agent=='Budget Coordinator' for x in events)
    diagnostics=[json.loads(x.message) for x in r.trace if x.action=='budget_diagnostics']
    assert diagnostics[0][0]['minimum_reduction_twd']==420

def test_does_not_empty_day_or_mutate_input():
    q=request(budget_twd=2700); e=evidence()
    d=Draft.model_validate(draft(b=('mock_09','mock_11')))
    before=d.model_dump()
    assert trim_optional_stops(d,assemble(d,q,e),q,e)==(None,[])
    assert d.model_dump()==before

def test_unknown_cost_is_not_treated_as_free():
    q=request(budget_twd=3500); e=evidence()
    d=Draft.model_validate(six_stop_draft())
    d.options[1].days[0].stops[0].attraction_id='mock_20'
    assert trim_optional_stops(d,assemble(d,q,e),q,e)==(None,[])

def test_no_repair_if_nonbudget_error(simulate):
    q=request(); simulate([six_stop_draft()]); old=facade.plan_trip(q)
    invalid=six_stop_draft()
    invalid['options'][1]['days'][0]['stops'][1]['start_time']='09:30'
    cheap=draft()
    calls=simulate([invalid,cheap])
    r=facade.revise_trip(old,q.model_copy(update={'budget_twd':3500}))
    assert r.status=='ok' and len(calls)==2
    assert not any(x.action=='trim_optional_stops' for x in r.trace)

def test_repaired_candidate_must_pass_same_validator(simulate):
    q=request(); simulate([six_stop_draft()]); old=facade.plan_trip(q)
    def validate(candidate,req):
        v=mock_validation.validate_plans(candidate,req)
        if candidate.options[1].total_cost_twd==3320:
            return ValidationResult(passed=False,checks=v.checks,issues=v.issues+[ValidationIssue(code='OTHER_RULE',severity='error',message='test')])
        return v
    validator=SimpleNamespace(validate_request=mock_validation.validate_request,validate_plans=validate)
    calls=simulate([six_stop_draft(),draft()],validator=validator)
    r=facade.revise_trip(old,q.model_copy(update={'budget_twd':3500}))
    assert r.status=='ok' and len(calls)==2 and 'OTHER_RULE' in calls[1]
    assert [x.status for x in r.trace if x.action=='validate_plans']==['error','error','success']

def test_timeout_retains_prior_budget_diagnostics(simulate):
    q=request(); simulate([six_stop_draft()]); old=facade.plan_trip(q)
    class APITimeoutError(Exception): pass
    bad=draft(b=('mock_09','mock_11'))
    calls=simulate([bad,APITimeoutError()])
    r=facade.revise_trip(old,q.model_copy(update={'budget_twd':2700}))
    assert r.status=='error' and r.error_code=='AGENT_ERROR' and len(calls)==2
    assert any(x.action=='budget_diagnostics' and 'minimum_reduction_twd' in x.message for x in r.trace)
    assert 'APITimeoutError' in r.message
