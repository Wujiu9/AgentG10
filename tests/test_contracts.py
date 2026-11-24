import json
from pathlib import Path
import pytest
from pydantic import ValidationError
from core.contracts import TripRequest, PlanningResponse, PriceItem, WeatherInfo

F = Path(__file__).parent / 'fixtures'
def read(name):
    return json.loads((F / (name+'.json')).read_text(encoding='utf-8'))

@pytest.mark.parametrize('name', ['trip_request','trip_request_revision'])
def test_request(name):
    r=TripRequest.model_validate(read(name))
    assert TripRequest.model_validate_json(r.model_dump_json()) == r

@pytest.mark.parametrize('name', ['planning_response_success','planning_response_error','planning_response_revision'])
def test_response(name):
    r=PlanningResponse.model_validate(read(name))
    assert r.data_mode=='mock' and not r.trace
    assert PlanningResponse.model_validate_json(r.model_dump_json()) == r

@pytest.mark.parametrize('key,value',[('days',0),('party_size',7),('budget_twd',0),('budget_twd',True),('destination','新北市'),('start_date','2026-02-30')])
def test_bad_request(key,value):
    r=read('trip_request');r[key]=value
    with pytest.raises(ValidationError): TripRequest.model_validate(r)

def test_override_outside():
    r=read('trip_request_revision');r['weather_override']['date']='2026-12-10'
    with pytest.raises(ValidationError): TripRequest.model_validate(r)

def test_unknown_price():
    p=dict(category='admission',amount_twd=None,unit='person',evidence='unknown')
    assert PriceItem.model_validate(p).amount_twd is None
    p['amount_twd']=0
    with pytest.raises(ValidationError): PriceItem.model_validate(p)

def test_verified_source():
    with pytest.raises(ValidationError): PriceItem(category='admission',amount_twd=0,unit='person',evidence='verified')

def test_scenario_probability():
    with pytest.raises(ValidationError): WeatherInfo(date='2026-12-05',condition='rain',status='scenario',precipitation_probability=90)

@pytest.mark.parametrize('change',['total','duplicate','missing','difference','subtotal','reference','duration','negative_remaining'])
def test_corrupt_response(change):
    r=read('planning_response_success'); a=r['options'][0]
    if change=='total': a['total_cost_twd']+=1
    elif change=='duplicate': r['options'][1]['option_id']='economy'
    elif change=='missing': r['options'].pop()
    elif change=='difference': r['comparison']['cost_difference_twd']+=1
    elif change=='subtotal': a['cost_items'][0]['subtotal_twd']+=1
    elif change=='reference': a['days'][0]['stops'][0]['cost_refs']=['absent']
    elif change=='duration': a['days'][0]['stops'][0]['duration_minutes']=30
    elif change=='negative_remaining': a['remaining_budget_twd']=-1
    with pytest.raises(ValidationError): PlanningResponse.model_validate(r)

def test_fixture_budget_and_revision():
    r=PlanningResponse.model_validate(read('planning_response_success'))
    r2=PlanningResponse.model_validate(read('planning_response_revision'))
    for response,request in [(r,read('trip_request')),(r2,read('trip_request_revision'))]:
        for o in response.options:
            assert o.remaining_budget_twd==request['budget_twd']-o.total_cost_twd
    assert r2.revision.previous_request_id==r.request_id
    for a,b,c in zip(r.options,r2.options,r2.revision.changes):
        assert c.cost_delta_twd==b.total_cost_twd-a.total_cost_twd
        assert c.added_attraction_ids and c.removed_attraction_ids
