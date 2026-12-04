"""Unit tests covering Work Package C (P0 items T02, T03, T04, T08, T09, T10, T13, T14 + integration fixes)."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from core.contracts import (
    Attraction,
    Comparison,
    DayPlan,
    PlanningResponse,
    PlanOption,
    PriceItem,
    Stop,
    ToolError,
    TripRequest,
    ValidationResult,
)
from tools.attractions import save_attractions_cache, search_attractions
from tools.prices import build_cost_line, get_estimated_price_template, get_price_info, summarize_costs
from tools.weather import build_scenario_weather, get_weather
from validation.rules import validate_plans, validate_request

TAIPEI_TZ = timezone(timedelta(hours=8))
NOW = datetime(2026, 11, 27, 0, 0, 0, tzinfo=TAIPEI_TZ)
TODAY = date(2026, 11, 27)
TRIP_START = date(2026, 12, 5)


def _make_attraction(
    attr_id: str,
    name: str,
    *,
    district: str = "中正區",
    lat: float | None = 25.035,
    lon: float | None = 121.520,
    indoor: bool | None = True,
    admission: PriceItem | None = None,
) -> Attraction:
    return Attraction(
        id=attr_id,
        name=name,
        district=district,
        address=f"臺北市{district}測試路1號",
        latitude=lat,
        longitude=lon,
        tags=["文化", "室內" if indoor else "戶外"],
        indoor=indoor,
        opening_hours="09:00-17:00",
        admission=admission,
        source_url=f"https://www.travel.taipei/zh-tw/attraction/details/{attr_id}",
        fetched_at=NOW,
    )


def _build_option(
    option_id: str,
    label: str,
    request: TripRequest,
    stops_by_day: list[list[Stop]],
    cost_items: list,
) -> PlanOption:
    breakdown, total, remaining = summarize_costs(cost_items, request.budget_twd)
    days = [
        DayPlan(date=request.start_date + timedelta(days=i), stops=stops_by_day[i])
        for i in range(request.days)
    ]
    return PlanOption(
        option_id=option_id,
        label=label,
        days=days,
        cost_breakdown=breakdown,
        cost_items=cost_items,
        total_cost_twd=total,
        remaining_budget_twd=remaining,
    )


def test_t02_invalid_request_days_and_party_size():
    res_days = validate_request(
        {
            "destination": "臺北市",
            "start_date": "2026-12-05",
            "days": 0,
            "party_size": 2,
            "budget_twd": 5000,
        },
        today=TODAY,
    )
    assert res_days.passed is False
    assert any(i.code == "INVALID_REQUEST" for i in res_days.issues)

    res_party = validate_request(
        {
            "destination": "臺北市",
            "start_date": "2026-12-05",
            "days": 2,
            "party_size": 7,
            "budget_twd": 5000,
        },
        today=TODAY,
    )
    assert res_party.passed is False
    assert any(i.code == "INVALID_REQUEST" for i in res_party.issues)

    past_req = TripRequest(start_date=date(2026, 11, 1), days=1, party_size=2, budget_twd=3000)
    res_past = validate_request(past_req, today=TODAY)
    assert res_past.passed is False


def test_t03_and_t13_attractions_cache_fallback_and_api_error(tmp_path: Path):
    cache_file = tmp_path / "attractions_cache.json"
    sample = [
        _make_attraction("taipei_1", "國立中正紀念堂", indoor=True),
        _make_attraction("taipei_2", "大安森林公園", district="大安區", indoor=False),
    ]
    save_attractions_cache(sample, cache_file)

    with patch("tools.attractions._fetch_from_api", side_effect=ToolError("API_ERROR", "連線逾時")):
        got = search_attractions(["文化"], limit=5, cache_path=cache_file, allow_cache_fallback=True)
        assert len(got) >= 1
        assert got[0].fetched_at == NOW

    missing_cache = tmp_path / "none.json"
    with patch("tools.attractions._fetch_from_api", side_effect=ToolError("API_ERROR", "連線逾時")):
        with pytest.raises(ToolError) as exc_info:
            search_attractions(["文化"], limit=5, cache_path=missing_cache, allow_cache_fallback=True)
        assert exc_info.value.error_code == "API_ERROR"


def test_t04_weather_forecast_unavailable_and_scenario():
    fake_payload = {
        "daily": {
            "time": ["2026-12-05"],
            "weather_code": [61],
            "precipitation_probability_max": [75],
        }
    }

    class _FakeResp:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self):
            import json
            return json.dumps(fake_payload).encode("utf-8")

    with patch("tools.weather.urlopen", return_value=_FakeResp()):
        w_ok = get_weather(date(2026, 12, 5), "臺北市")
        assert w_ok.status == "forecast"
        assert w_ok.precipitation_probability == 75.0
        assert w_ok.condition == "小雨"

        w_out = get_weather(date(2027, 1, 15), "臺北市")
        assert w_out.status == "unavailable"
        assert w_out.precipitation_probability is None

    with patch("tools.weather.urlopen", side_effect=OSError("network down")):
        w_fail = get_weather(date(2026, 12, 5), "臺北市")
        assert w_fail.status == "unavailable"
        assert w_fail.precipitation_probability is None

    w_scn = build_scenario_weather(date(2026, 12, 6), "rain")
    assert w_scn.status == "scenario"
    assert w_scn.precipitation_probability is None


def test_t08_price_verification_and_cost_calculation(tmp_path: Path):
    # 測試數字 ID 直接查詢（taipei_257 = 國立臺灣博物館_古生物館）
    ntm_prices = get_price_info("taipei_257")
    assert ntm_prices[0].evidence == "verified"
    assert ntm_prices[0].amount_twd == 30

    # 測試從快取反查未寫死 ID 的免費景點（例如艋舺夜市 taipei_3813）
    cache_file = tmp_path / "attractions_cache.json"
    save_attractions_cache(
        [_make_attraction("taipei_3813", "艋舺夜市(俗稱萬華夜市)", district="萬華區", indoor=False)],
        cache_file,
    )
    night_market_prices = get_price_info("taipei_3813", cache_path=cache_file)
    assert night_market_prices[0].evidence == "verified"
    assert night_market_prices[0].amount_twd == 0

    zoo_prices = get_price_info("臺北市立動物園")
    assert zoo_prices[0].evidence == "verified"
    assert zoo_prices[0].amount_twd == 100

    unknown_prices = get_price_info("taipei_unknown_9999", cache_path=cache_file)
    assert unknown_prices[0].evidence == "unknown"
    assert unknown_prices[0].amount_twd is None

    # 2 天 2 人（與 core/planning.py 對齊）：門票 100*2=200、餐飲 200*(2*2)=800、交通 80*(2*2)=320、住宿 800*(1房*1晚)=800 -> 總額 2120
    items = [
        build_cost_line("c1", "動物園門票", zoo_prices[0], party_size=2, days=2),
        build_cost_line("c2", "餐飲估算", get_estimated_price_template("economy", "food"), party_size=2, days=2),
        build_cost_line("c3", "交通估算", get_estimated_price_template("economy", "transport"), party_size=2, days=2),
        build_cost_line("c4", "住宿估算", get_estimated_price_template("economy", "lodging"), party_size=2, days=2),
    ]
    breakdown, total, remaining = summarize_costs(items, budget_twd=5000)
    assert breakdown.admission == 200
    assert breakdown.food == 800
    assert breakdown.transport == 320
    assert breakdown.lodging == 800
    assert total == 2120
    assert remaining == 2880


def test_t09_over_budget_detected():
    req = TripRequest(start_date=TRIP_START, days=1, party_size=2, budget_twd=300)
    a1 = _make_attraction("taipei_a1", "景點一")
    a2 = _make_attraction("taipei_a2", "景點二")

    stop1 = Stop(attraction_id=a1.id, attraction=a1, start_time=time(9, 0), end_time=time(11, 0), duration_minutes=120)
    stop2 = Stop(attraction_id=a2.id, attraction=a2, start_time=time(13, 0), end_time=time(15, 0), duration_minutes=120)

    food_econ = build_cost_line("f1", "餐飲", get_estimated_price_template("economy", "food"), 2, 1)
    food_bal = build_cost_line("f2", "餐飲", get_estimated_price_template("balanced", "food"), 2, 1)

    econ = _build_option("economy", "經濟型", req, [[stop1]], [food_econ])
    bal = _build_option("balanced", "均衡型", req, [[stop2]], [food_bal])

    resp = PlanningResponse(
        request_id="req-t09",
        options=[econ, bal],
        comparison=Comparison(cost_difference_twd=300, summary="測試差額"),
        validation=ValidationResult(passed=False, issues=[], checks=[]),
        status="partial",
        error_code="PENDING_VALIDATION",
        message="待規則驗證",
    )
    val = validate_plans(resp, req, today=TODAY)
    assert val.passed is False
    assert any(i.code == "OVER_BUDGET" for i in val.issues)


def test_t10_duplicate_attraction_and_time_overlap():
    req = TripRequest(start_date=TRIP_START, days=1, party_size=1, budget_twd=5000)
    a1 = _make_attraction("taipei_dup", "重複景點")
    a2 = _make_attraction("taipei_other", "其他景點")

    s1 = Stop(attraction_id=a1.id, attraction=a1, start_time=time(9, 0), end_time=time(11, 0), duration_minutes=120)
    s2 = Stop(attraction_id=a1.id, attraction=a1, start_time=time(10, 30), end_time=time(12, 0), duration_minutes=90)
    s3 = Stop(attraction_id=a2.id, attraction=a2, start_time=time(13, 0), end_time=time(15, 0), duration_minutes=120)

    c1 = build_cost_line("c1", "餐飲", get_estimated_price_template("economy", "food"), 1, 1)
    c2 = build_cost_line("c2", "餐飲", get_estimated_price_template("balanced", "food"), 1, 1)

    econ = _build_option("economy", "經濟型", req, [[s1, s2]], [c1])
    bal = _build_option("balanced", "均衡型", req, [[s3]], [c2])

    resp = PlanningResponse(
        request_id="req-t10",
        options=[econ, bal],
        comparison=Comparison(cost_difference_twd=150, summary="差異"),
        validation=ValidationResult(passed=False, issues=[], checks=[]),
        status="partial",
        error_code="PENDING_VALIDATION",
        message="待驗證",
    )
    val = validate_plans(resp, req, today=TODAY)
    codes = {i.code for i in val.issues}
    assert val.passed is False
    assert "DUPLICATE_ATTRACTION" in codes
    assert "TIME_OVERLAP" in codes


def test_t14_missing_coords_and_unknown_price():
    req = TripRequest(start_date=TRIP_START, days=1, party_size=2, budget_twd=5000)
    a_no_coord = _make_attraction("taipei_nocoord", "缺座標景點", lat=None, lon=None)
    a_ok = _make_attraction("taipei_ok", "正常景點")

    s1 = Stop(attraction_id=a_no_coord.id, attraction=a_no_coord, start_time=time(9, 0), end_time=time(11, 0), duration_minutes=120)
    s2 = Stop(attraction_id=a_ok.id, attraction=a_ok, start_time=time(13, 0), end_time=time(15, 0), duration_minutes=120)

    unknown_line = build_cost_line("u1", "未知門票", get_price_info("taipei_nocoord")[0], 2, 1)
    ok_line = build_cost_line("f1", "餐飲", get_estimated_price_template("balanced", "food"), 2, 1)

    econ = _build_option("economy", "經濟型", req, [[s1]], [unknown_line])
    bal = _build_option("balanced", "均衡型", req, [[s2]], [ok_line])

    resp = PlanningResponse(
        request_id="req-t14",
        options=[econ, bal],
        comparison=Comparison(cost_difference_twd=None, summary="含未知費用"),
        validation=ValidationResult(passed=False, issues=[], checks=[]),
        status="partial",
        error_code="UNKNOWN_PRICE",
        message="含未知價格",
    )
    val = validate_plans(resp, req, today=TODAY)
    codes = {i.code for i in val.issues}
    assert "MISSING_COORDINATES" in codes
    assert "UNKNOWN_PRICE" in codes


def test_empty_day_rejected():
    req = TripRequest(start_date=TRIP_START, days=2, party_size=2, budget_twd=8000)
    a1 = _make_attraction("taipei_d1", "第一天景點")
    a2 = _make_attraction("taipei_d2", "第二天景點")

    s1 = Stop(attraction_id=a1.id, attraction=a1, start_time=time(9, 0), end_time=time(11, 0), duration_minutes=120)
    s2 = Stop(attraction_id=a2.id, attraction=a2, start_time=time(13, 0), end_time=time(15, 0), duration_minutes=120)

    c1 = build_cost_line("c1", "餐飲", get_estimated_price_template("economy", "food"), 2, 2)
    c2 = build_cost_line("c2", "餐飲", get_estimated_price_template("balanced", "food"), 2, 2)

    # economy 第二天空白，應該被擋下
    econ = _build_option("economy", "經濟型", req, [[s1], []], [c1])
    bal = _build_option("balanced", "均衡型", req, [[s1], [s2]], [c2])

    resp = PlanningResponse(
        request_id="req-empty-day",
        options=[econ, bal],
        comparison=Comparison(cost_difference_twd=600, summary="差異"),
        validation=ValidationResult(passed=False, issues=[], checks=[]),
        status="partial",
        error_code="PENDING_VALIDATION",
        message="待驗證",
    )
    val = validate_plans(resp, req, today=TODAY)
    assert val.passed is False
    assert any(i.code == "NO_FEASIBLE_PLAN" and i.option_id == "economy" for i in val.issues)
