from datetime import date,timedelta
import pytest
from core.contracts import TripRequest, PlanningResponse
from core.planning import assemble,compare,revision
from travel_agents.planner_agent import Draft,build_planner
from travel_agents.tool_adapters import Evidence
from tests.mocks import mock_tools, mock_validation

def request(**kw):
    return TripRequest(start_date=date.today()+timedelta(days=2),days=1,party_size=2,budget_twd=5000,**kw)
def draft():
    return Draft.model_validate({'summary':'test','options':[{'option_id':oid,'summary':'test','days':[{'day_index':0,'stops':[{'attraction_id':id,'start_time':'09:00','end_time':'10:00','activity':'test'}]}]} for oid,id in [('economy','mock_02'),('balanced','mock_10')]]})
def evidence():
    e=Evidence(mock_tools,[]); e.call('search_attractions',[],20); return e

def test_costs():
    p=assemble(draft(),request(),evidence()); assert p[0].total_cost_twd==560; assert p[1].total_cost_twd==960; assert compare(p,'test').cost_difference_twd==400

def test_unknown():
    d=draft(); d.options[0].days[0].stops[0].attraction_id='mock_20'; assert assemble(d,request(),evidence())[0].total_cost_twd is None

def test_fake_id():
    d=draft(); d.options[0].days[0].stops[0].attraction_id='invented'
    with pytest.raises(KeyError): assemble(d,request(),evidence())

def test_trace_failure():
    e=Evidence(mock_tools.MockTools(['search_attractions']),[]); assert 'API_ERROR' in e.call('search_attractions',[],20); assert e.trace[-1].status=='error'

def test_rain():
    r=request(); r=request(weather_override={'date':r.start_date,'condition':'rain','mode':'scenario'}); assert assemble(draft(),r,evidence())[0].days[0].weather.status=='scenario'

def test_tool_limit():
    e=evidence(); e.calls=45; assert 'TOOL_LIMIT' in e.call('search_attractions',[],20)

def test_sdk_build():
    pytest.importorskip('agents'); from agents import RunConfig
    a=build_planner('test-model',evidence(),request(),RunConfig(tracing_disabled=True)); assert a.name=='Travel Planner'; assert a.tools[0].name=='research_trip'
