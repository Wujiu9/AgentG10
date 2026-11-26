"""Regression for real-model A01 arithmetic inconsistency; no network calls."""
from datetime import date, timedelta
from core.contracts import TripRequest
from core.planning import assemble, compare
from travel_agents.planner_agent import Draft
from travel_agents.tool_adapters import Evidence
from tests.mocks import mock_tools

def _plans(balanced=('mock_09','mock_10','mock_14','mock_17')):
    request=TripRequest(start_date=date.today()+timedelta(days=2),days=2,party_size=2,budget_twd=5000)
    evidence=Evidence(mock_tools,[])
    evidence.call('search_attractions',[],20)
    options=[]
    for oid, ids in [('economy',('mock_01','mock_02','mock_05','mock_06')),('balanced',balanced)]:
        days=[{'day_index':i,'stops':[{'attraction_id':v,'start_time':f'{9+4*j:02}:00','end_time':f'{10+4*j:02}:00','activity':'測試'} for j,v in enumerate(ids[i*2:i*2+2])]} for i in range(2)]
        options.append({'option_id':oid,'summary':'錯誤門票475，總額2995，餘額2005','days':days})
    return assemble(Draft.model_validate({'options':options,'summary':'錯誤差額1075'}),request,evidence)

def test_a01_summary_uses_computed_amounts():
    a,b=_plans()
    assert (a.total_cost_twd,b.total_cost_twd)==(1920,3420)
    assert b.cost_breakdown.admission==900
    assert b.remaining_budget_twd==1580
    for value in ('NT$900','NT$3,420','NT$1,580'):
        assert value in b.strategy_summary
    for value in ('475','2995','2005'):
        assert value not in b.strategy_summary

def test_comparison_summary_uses_actual_delta():
    plans=_plans()
    c=compare(plans,'錯誤差額1075')
    assert c.cost_difference_twd==1500
    assert '多 NT$1,500' in c.summary
    assert '1075' not in c.summary

def test_unknown_price_not_displayed_as_free_or_total():
    a,b=_plans(('mock_09','mock_10','mock_14','mock_20'))
    assert b.total_cost_twd is None and b.remaining_budget_twd is None
    assert '總額 未確認，預算餘額 未確認' in b.strategy_summary
    c=compare([a,b],'免費')
    assert c.cost_difference_twd is None
    assert '暫無法比較費用' in c.summary
