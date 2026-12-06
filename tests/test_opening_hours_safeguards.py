"""Regression of observed G3 data/validation limitations; offline only."""
import json
from datetime import date, datetime, time, timezone

import pytest
from core import facade
from tools.attractions import (
    _infer_indoor, _normalize_raw_item, load_attractions_cache, DEFAULT_CACHE_PATH,
)
from validation import rules
from tests.test_offline_flow import request, draft, simulate
from tests.test_agent_stages import harness

MON = date(2026, 12, 7)
TUE = date(2026, 12, 8)
SUN = date(2026, 12, 13)


def check(hours, day=TUE, start=time(10), end=time(12)):
    return rules.check_opening_hours(hours, day, start, end)[0]


def test_all_day_does_not_override_weekly_closure():
    hours = '週一休館，其餘24小時開放'
    assert check(hours, MON) == 'CLOSED_DAY'
    assert check(hours, TUE) is None


def test_weekday_qualified_all_day():
    hours = '週二至週日 24小時開放'
    assert check(hours, MON) == 'CLOSED_DAY'
    assert check(hours, SUN) is None


def test_weekday_only_full_day():
    assert check('平日24小時開放', SUN) == 'CLOSED_DAY'
    assert check('平日24小時開放', MON) is None
    assert check('週二全天候開放', MON) == 'CLOSED_DAY'
    assert check('週二全天候開放', TUE) is None


def test_full_day_numeric():
    assert check('每日 00:00-24:00', MON, time(5), time(22)) is None


def test_non_holiday_does_not_match_holiday_substring():
    hours = '非假日：09:00-17:00'
    assert check(hours, SUN) == 'CLOSED_DAY'
    assert check(hours, TUE) is None


def test_separate_weekend_hours():
    hours = '非假日：09:00-17:00，假 日：10:00-18:00'
    assert check(hours, SUN, time(9), time(11)) == 'OUTSIDE_OPENING_HOURS'
    assert check(hours, SUN, time(17), time(18)) is None


def test_observation_deck_not_airport_hours():
    hours = '每日9:00~21:00 機場開放時間 : 05:00 ~ 23:00'
    assert check(hours, TUE, time(6), time(8)) == 'OUTSIDE_OPENING_HOURS'
    assert check(hours, TUE, time(10), time(12)) is None


def test_mixed_scope_not_confirmed_as_open_all_day():
    a = next(a for a in load_attractions_cache() if a.name == '松山文創園區')
    assert check(a.opening_hours, TUE, time(2), time(3)) == 'OPENING_HOURS_UNCONFIRMED'


@pytest.mark.parametrize('hours', [None, '', '依活動而定', '開放空間', '夏令時間 09:00-17:00 冬令時間 10:00-16:00'])
def test_unconfirmed_hours_warn(hours):
    assert check(hours) == 'OPENING_HOURS_UNCONFIRMED'


def test_baoan_cache_and_older_cache_normalization(tmp_path):
    raw = next(a for a in json.loads(DEFAULT_CACHE_PATH.read_text(encoding='utf-8')) if a['id'] == 'taipei_61')
    assert raw['indoor'] is None and '室內' not in raw['tags']
    raw.update(indoor=True, tags=['文化', '室內'])
    cache = tmp_path / 'old.json'
    cache.write_text(json.dumps([raw], ensure_ascii=False), encoding='utf-8')
    a = load_attractions_cache(cache)[0]
    assert a.indoor is None and a.tags == ['文化']


def test_baoan_api_refresh():
    assert _infer_indoor('大龍峒保安宮', ['室內', '藝文館所'], '文化館') is None
    a = _normalize_raw_item({'id':61, 'name':'大龍峒保安宮', 'district':'大同區',
                            'address':'臺北市大同區哈密街61號',
                            'category':[{'name':'室內'}, {'name':'文化'}],
                            'open_time':'每日06:00~22:00'}, datetime.now(timezone.utc))
    assert a.indoor is None and '室內' not in a.tags
    assert a.opening_hours == '每日06:00~22:00'
    assert _infer_indoor('國立臺灣博物館_古生物館', ['文化']) is True


def test_warning_reaches_plan_and_validator(simulate):
    simulate([draft()], validator=rules)
    result = facade.plan_trip(request())
    assert result.status == 'ok' and result.validation.passed
    assert any(i.code == 'OPENING_HOURS_UNCONFIRMED' and i.severity == 'warning' for i in result.validation.issues)
    assert all(any('請行前確認' in w and '營業時間' in w for w in p.warnings) for p in result.options)


def test_planner_instructions_include_opening_hours(harness):
    harness.run()
    planner = harness.calls[-1][0]
    assert 'opening_hours' in planner.instructions and '休館日' in planner.instructions
