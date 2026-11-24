from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import pytest
from core.contracts import PlanningResponse, TripRequest, ToolError
from tests.mocks.mock_tools import search_attractions, get_weather, get_price_info, MockTools
from tests.mocks.mock_validation import validate_request, validate_plans

FIXTURES = Path(__file__).parent / 'fixtures'


def sample():
    r = TripRequest.model_validate_json((FIXTURES/'trip_request.json').read_text(encoding='utf-8'))
    p = PlanningResponse.model_validate_json((FIXTURES/'planning_response_success.json').read_text(encoding='utf-8'))
    r.start_date = datetime.now(timezone(timedelta(hours=8))).date()+timedelta(days=1)
    for plan in p.options:
        for i, day in enumerate(plan.days):
            day.date = r.start_date+timedelta(days=i)
            if day.weather:
                day.weather.date = day.date
    return p,r


def test_catalog():
    data=search_attractions([],20)
    assert len(data)==len({a.id for a in data})==20
    assert all(a.id.startswith('mock_') and a.latitude is None for a in data)
    assert any(a.indoor for a in data) and any(not a.indoor for a in data)


def test_preferences():
    assert all(a.indoor for a in search_attractions(['室內'],5))


def test_unknown_price():
    p=get_price_info('mock_20')[0]
    assert p.amount_twd is None and p.evidence=='unknown'


def test_weather():
    w=get_weather(date.today(),'臺北市')
    assert w.status=='unavailable' and w.precipitation_probability is None


@pytest.mark.parametrize('method,args',[('search_attractions',([],20)),('get_weather',(date.today(),'臺北市')),('get_price_info',('mock_01',))])
def test_failure(method,args):
    with pytest.raises(ToolError,match='模擬工具失敗'):
        getattr(MockTools([method]),method)(*args)


def test_valid_fixture():
    p,r=sample()
    assert validate_plans(p,r).passed


def test_budget():
    p,r=sample(); r.budget_twd=1
    assert 'OVER_BUDGET' in {i.code for i in validate_plans(p,r).issues}


def test_overlap_duplicate():
    p,r=sample(); stops=p.options[0].days[0].stops; stops.append(stops[0].model_copy(deep=True))
    result=validate_plans(p,r)
    assert not result.passed
    assert {'TIME_OVERLAP','DUPLICATE_ATTRACTION'} <= {i.code for i in result.issues}


def test_past():
    p,r=sample(); r.start_date=date(2000,1,1)
    assert not validate_request(r).passed


def test_missing_attraction():
    with pytest.raises(ToolError): get_price_info('not-found')
