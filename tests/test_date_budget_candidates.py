"""Regression for date/option candidate filters; no external APIs or LLM."""
import json
from datetime import date
from core.feasibility import assess_evidence
from travel_agents.planner_agent import evidence_payload
from tests.test_feasibility import stop, evidence
from tests.test_offline_flow import request
from tests.test_agent_stages import harness


def attr(i, amount, hours=None, indoor=True, unit='person'):
    return stop(i, amount, indoor, unit).model_copy(update={'opening_hours':hours})


def q(**kwargs):
    return request(**({'start_date':date(2026,12,8), 'budget_twd':2550}|kwargs))


def test_closed_tuesday_available_wednesday():
    e=evidence(attr(1,0,'週三至週日 10:00-18:00'),attr(2,0))
    p=json.loads(evidence_payload(e,q(),selectable_only=True))
    assert 'mock_01' not in p['allowed_ids_by_day']['0']
    assert 'mock_01' in p['allowed_ids_by_day']['1']


def test_night_market_not_excluded_merely_for_noon_probe():
    e=evidence(attr(1,0,'每日 17:00-23:00'))
    p=json.loads(evidence_payload(e,q(),selectable_only=True))
    assert 'mock_01' in p['allowed_ids_by_day']['0']


def test_individual_group_ticket_cap_by_option():
    e=evidence(attr(1,15),attr(2,16),attr(3,30,unit='group'),attr(4,None),attr(5,0))
    p=json.loads(evidence_payload(e,q(),selectable_only=True))
    caps=p['allowed_ids_by_option_day']
    assert p['budget_limits']['balanced']['admission_cap_twd']==30
    assert caps['balanced']['0']==['mock_05','mock_01','mock_03']
    assert 'mock_02' in caps['economy']['0']
    assert 'mock_04' not in caps['economy']['0']


def test_unknown_hours_retained_but_rain_and_price_still_intersect():
    e=evidence(attr(1,0,None,False),attr(2,0,'依活動而定'),attr(3,100),attr(4,0,'週二 10:00-17:00'))
    req=q(weather_override={'date':date(2026,12,9),'condition':'rain'})
    p=json.loads(evidence_payload(e,req,selectable_only=True))
    assert p['allowed_ids_by_option_day']['balanced']['1']==['mock_02']
    assert 'mock_01' in p['allowed_ids_by_option_day']['balanced']['0']
    assert p['weather'][-1]['status']=='scenario'


def test_distinct_dates_need_matching_not_just_candidate_count():
    e=evidence(attr(1,0,'週二 09:00-17:00'),attr(2,0,'週二 09:00-17:00'))
    r=assess_evidence(e,q())
    assert r['eligible_counts_by_day']==[2,0]
    assert r['minimum_group_admission_twd'] is None and r['code']=='DATA_INSUFFICIENT'


def test_date_constraints_raise_minimum_ticket_lower_bound():
    e=evidence(attr(1,0,'週二 09:00-17:00'),attr(2,0,'週二 09:00-17:00'),attr(3,16,'週三 09:00-17:00'))
    r=assess_evidence(e,q())
    assert r['minimum_group_admission_twd']==32
    assert r['code']=='CANDIDATE_BUDGET_INSUFFICIENT'


def test_matching_uses_each_id_once_even_with_multiple_eligible_dates():
    e=evidence(attr(1,0),attr(2,10,'週二 09:00-17:00'),attr(3,20,'週三 09:00-17:00'))
    r=assess_evidence(e,q())
    assert r['minimum_group_admission_twd']==20 and r['code'] is None


def test_three_day_rain_distinct_lower_bound():
    e=evidence(attr(1,0,None,False),attr(2,10,'週二 09:00-17:00'),attr(3,15,'週三 09:00-17:00'),attr(4,50,None,False))
    req=q(days=3,budget_twd=5000,weather_override={'date':date(2026,12,9),'condition':'rain'})
    assert assess_evidence(e,req)['minimum_group_admission_twd']==50


def test_real_draft_prompt_carries_option_specific_candidate_rule(harness):
    harness.run()
    _, prompt, _ = harness.calls[-1]
    assert 'allowed_ids_by_option_day[option_id][day_index]' in prompt
    assert '同一方案跨日也不得重複' in prompt
    assert '仍須依 opening_hours' in prompt


def test_cached_tea_house_and_railway_on_actual_test_dates():
    from tools.attractions import load_attractions_cache
    names={'taipei_2261','taipei_2576','taipei_3676'}
    e=evidence(*(a for a in load_attractions_cache() if a.id in names))
    p=json.loads(evidence_payload(e,q(),selectable_only=True))
    allowed=p['allowed_ids_by_option_day']
    assert 'taipei_2261' not in allowed['economy']['0']
    assert 'taipei_2261' in allowed['economy']['1']
    assert 'taipei_2576' in allowed['economy']['0']
    assert 'taipei_2576' not in allowed['balanced']['0']
    assert 'taipei_3676' in allowed['balanced']['0']
    assert assess_evidence(e,q())['minimum_group_admission_twd']==0
