"""Facade regression: scripted runner, no SDK, no network, no actual agent events.
The runner below injects only synthetic research and draft results for tests.
"""
import sys
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
import pytest
from core import config, facade
from core.contracts import TripRequest, PlanningResponse
from core.tracing import record
from tests.mocks import mock_tools, mock_validation


def request(**changes):
    values=dict(start_date=datetime.now(timezone(timedelta(hours=8))).date()+timedelta(days=3),days=2,party_size=2,budget_twd=5000,preferences=['文化','美食'])
    return TripRequest(**(values | changes))


def draft(a=('mock_01','mock_03'), b=('mock_09','mock_11')):
    return {'summary':'測試雙方案','options':[{'option_id':oid,'summary':'測試策略','days':[{'day_index':i,'stops':[{'attraction_id':v,'start_time':'09:00','end_time':'10:00','activity':'測試'}]} for i,v in enumerate(ids)]} for oid,ids in [('economy',a),('balanced',b)]]}


@pytest.fixture
def simulate(monkeypatch):
    monkeypatch.setenv('TRAVEL_DATA_MODE','mock')
    monkeypatch.setattr(config,'course_config',lambda: SimpleNamespace(output_mode='text'))
    monkeypatch.setattr(config,'build_model',lambda _: None)
    def setup(outputs, *, research=True, tools=mock_tools, validator=mock_validation):
        prompts=[]
        monkeypatch.setattr(facade,'_backend',lambda mode:(tools,validator))
        def build(model,evidence,req,run_config,output_mode):
            return SimpleNamespace(evidence=evidence,request=req)
        monkeypatch.setattr(facade,'build_planner',build)
        class ScriptedRunner:
            @staticmethod
            def run_sync(planner,prompt,**kwargs):
                prompts.append(prompt)
                e=planner.evidence
                if research and len(prompts)==1:
                    record(e.trace,'Data Researcher','run','started','synthetic test event')
                    e.call('search_attractions',[],20)
                    for i in range(planner.request.days):
                        e.call('get_weather',planner.request.start_date+timedelta(days=i),'臺北市')
                    record(e.trace,'Data Researcher','run','success','synthetic test event')
                result=outputs[min(len(prompts)-1,len(outputs)-1)]
                if isinstance(result,Exception): raise result
                return SimpleNamespace(final_output=result)
        monkeypatch.setitem(sys.modules,'agents',SimpleNamespace(Runner=ScriptedRunner,RunConfig=lambda **kw: SimpleNamespace(**kw)))
        monkeypatch.setattr(facade,'run_candidate',lambda planner,model,evidence,request,config,mode,prompt: ScriptedRunner.run_sync(planner,prompt))
        return prompts
    return setup


def codes(result):
    return {i.code for i in result.validation.issues}


def test_normal_two_options(simulate):
    calls=simulate([draft()]); result=facade.plan_trip(request())
    assert result.status=='ok' and result.validation.passed and len(calls)==1
    assert result.data_mode=='mock'
    assert [p.option_id for p in result.options]==['economy','balanced']
    assert [p.total_cost_twd for p in result.options]==[1920,2970]
    assert result.comparison.cost_difference_twd==1050
    assert PlanningResponse.model_validate_json(result.model_dump_json())==result
    assert all(any('天氣預報未取得' in w for w in p.warnings) for p in result.options)


def test_budget_too_low(simulate):
    calls=simulate([draft()]); result=facade.plan_trip(request(budget_twd=100))
    assert result.status=='error' and not result.validation.passed and 'OVER_BUDGET' in codes(result)
    assert len(calls)==3 and 'OVER_BUDGET' in calls[1]


def test_repair_budget(simulate):
    expensive=draft(b=('mock_09','mock_11')); cheap=draft(b=('mock_04','mock_06'))
    calls=simulate([expensive,cheap]); result=facade.plan_trip(request(budget_twd=2800))
    assert result.status=='ok' and len(calls)==2 and 'OVER_BUDGET' in calls[1]
    assert any('OVER_BUDGET' in e.message for e in result.trace if e.agent=='Validation')


def test_revision(simulate):
    r=request(); simulate([draft()]); old=facade.plan_trip(r)
    changed=request(start_date=r.start_date,budget_twd=2800,weather_override={'date':r.start_date+timedelta(days=1),'condition':'rain'})
    calls=simulate([draft(a=('mock_01','mock_02'),b=('mock_04','mock_06'))]); new=facade.revise_trip(old,changed)
    assert new.status=='ok' and new.revision.previous_request_id==old.request_id
    assert '舊行程' in calls[0] and 'mock_11' in calls[0]
    assert new.revision.changes[1].removed_attraction_ids==['mock_09','mock_11']
    assert new.revision.changes[1].cost_delta_twd==-450
    assert all(p.days[1].weather.status=='scenario' and p.days[1].stops[0].attraction.indoor for p in new.options)


def test_rain_repair(simulate):
    r=request(); r=request(start_date=r.start_date,weather_override={'date':r.start_date+timedelta(days=1),'condition':'rain'})
    calls=simulate([draft(),draft(a=('mock_01','mock_02'),b=('mock_09','mock_10'))]); result=facade.plan_trip(r)
    assert result.status=='ok' and len(calls)==2 and 'RAIN_OUTDOOR' in calls[1]


def test_unknown_price_rejected(simulate):
    simulate([draft(a=('mock_01','mock_20'))]); result=facade.plan_trip(request())
    assert result.status=='error' and 'UNKNOWN_PRICE' in codes(result)


def test_invalid_json_repair(simulate):
    calls=simulate(['not JSON',draft()]); result=facade.plan_trip(request())
    assert result.status=='ok' and len(calls)==2
    assert any(e.action=='assemble' and e.status=='error' for e in result.trace)


def test_invented_attraction(simulate):
    calls=simulate([draft(a=('fake-id','mock_03'))]); result=facade.plan_trip(request())
    assert result.status=='error' and 'INVALID_DRAFT' in codes(result) and len(calls)==3


def test_latest_failure_not_stale(simulate):
    simulate([draft(),'invalid','invalid']); result=facade.plan_trip(request(budget_twd=100))
    assert 'INVALID_DRAFT' in codes(result) and 'OVER_BUDGET' not in codes(result)


def test_no_research(simulate):
    calls=simulate([draft()],research=False); result=facade.plan_trip(request())
    assert result.status=='error' and len(calls)==3


def test_tool_failure(simulate):
    simulate([draft()],tools=mock_tools.MockTools(['search_attractions'])); result=facade.plan_trip(request())
    assert result.status=='error' and any(e.tool=='search_attractions' and e.status=='error' for e in result.trace)


def test_api_error_not_retried(simulate):
    calls=simulate([RuntimeError('private text not for trace')]); result=facade.plan_trip(request())
    assert result.status=='error' and result.error_code=='AGENT_ERROR' and len(calls)==1
    assert 'private text' not in result.model_dump_json()


def test_runner_valueerror_not_retried(simulate):
    calls=simulate([ValueError('provider configuration error')]); result=facade.plan_trip(request())
    assert result.error_code=='AGENT_ERROR' and len(calls)==1


def test_overlap_repair(simulate):
    bad=draft(); bad['options'][0]['days'][0]['stops'].append({'attraction_id':'mock_05','start_time':'09:30','end_time':'10:30','activity':'重疊'})
    calls=simulate([bad,draft()]); result=facade.plan_trip(request())
    assert result.status=='ok' and 'TIME_OVERLAP' in calls[1]


def test_duplicates_rejected(simulate):
    simulate([draft(a=('mock_01','mock_01'))]); result=facade.plan_trip(request())
    assert result.status=='error' and 'DUPLICATE_ATTRACTION' in codes(result)


def test_invalid_request_no_model(simulate):
    calls=simulate([draft()]); result=facade.plan_trip({'days':0})
    assert result.error_code=='INVALID_REQUEST' and not calls


def test_invalid_previous_no_model(simulate):
    calls=simulate([draft()]); old=facade.plan_trip({'days':0}); result=facade.revise_trip(old,request())
    assert result.error_code=='INVALID_PREVIOUS_RESPONSE' and not calls


def test_no_live_backend(monkeypatch):
    monkeypatch.setenv('TRAVEL_DATA_MODE','live')
    def missing(mode): raise ImportError('missing')
    monkeypatch.setattr(facade,'_backend',missing)
    result=facade.plan_trip(request()); assert result.error_code=='BACKEND_UNAVAILABLE' and result.data_mode=='live'


def test_validator_exception_not_retried(simulate):
    def bad(*args): raise ValueError('internal validator details')
    validator=SimpleNamespace(validate_request=mock_validation.validate_request,validate_plans=bad)
    calls=simulate([draft()],validator=validator); result=facade.plan_trip(request())
    assert result.error_code=='VALIDATION_ERROR' and len(calls)==1
    assert 'internal validator details' not in result.model_dump_json()


def test_backend_initialization_failure(monkeypatch):
    monkeypatch.setenv('TRAVEL_DATA_MODE','live')
    def bad(mode): raise RuntimeError('private initialization details')
    monkeypatch.setattr(facade,'_backend',bad)
    result=facade.plan_trip(request())
    assert result.error_code=='BACKEND_ERROR' and 'private initialization details' not in result.model_dump_json()


def test_weather_tool_failure_warning(simulate):
    simulate([draft()],tools=mock_tools.MockTools(['get_weather'])); result=facade.plan_trip(request())
    assert result.status=='ok'
    assert all(d.weather.status=='unavailable' for p in result.options for d in p.days)
    assert any(e.tool=='get_weather' and e.status=='error' for e in result.trace)
    assert all(any('天氣預報未取得' in w for w in p.warnings) for p in result.options)
