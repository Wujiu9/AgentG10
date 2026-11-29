"""Validation rules for TripRequest and PlanningResponse."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from pydantic import ValidationError

from core.contracts import (
    PlanningResponse,
    PlanOption,
    TripRequest,
    ValidationIssue,
    ValidationResult,
)
from tools.attractions import TAIPEI_DISTRICTS
from tools.prices import summarize_costs

TAIPEI_TZ = timezone(timedelta(hours=8))


def _today_taipei() -> date:
    return datetime.now(TAIPEI_TZ).date()


def validate_request(
    request: TripRequest | dict[str, Any],
    *,
    today: date | None = None,
) -> ValidationResult:
    """驗證使用者輸入條件（含過去日期、天數、人數、預算、目的地與模擬天氣範圍）。"""
    checks = [
        "schema",
        "destination",
        "start_date",
        "days",
        "party_size",
        "budget",
        "preferences",
        "weather_override",
    ]
    issues: list[ValidationIssue] = []
    ref_today = today or _today_taipei()

    if isinstance(request, dict):
        if request.get("destination", "臺北市") != "臺北市":
            issues.append(ValidationIssue(
                code="INVALID_REQUEST",
                severity="error",
                message="目的地僅支援「臺北市」。",
            ))
        days = request.get("days")
        if not isinstance(days, int) or isinstance(days, bool) or not (1 <= days <= 3):
            issues.append(ValidationIssue(
                code="INVALID_REQUEST",
                severity="error",
                message="旅遊天數須為 1 至 3 天的整數。",
            ))
        party_size = request.get("party_size")
        if not isinstance(party_size, int) or isinstance(party_size, bool) or not (1 <= party_size <= 6):
            issues.append(ValidationIssue(
                code="INVALID_REQUEST",
                severity="error",
                message="旅遊人數須為 1 至 6 人的整數。",
            ))
        budget = request.get("budget_twd")
        if not isinstance(budget, int) or isinstance(budget, bool) or budget <= 0:
            issues.append(ValidationIssue(
                code="INVALID_REQUEST",
                severity="error",
                message="整團總預算須為正整數（新臺幣）。",
            ))
        if issues:
            return ValidationResult(passed=False, issues=issues, checks=checks)
        try:
            req_obj = TripRequest.model_validate(request)
        except ValidationError as exc:
            issues.append(ValidationIssue(
                code="INVALID_REQUEST",
                severity="error",
                message=f"輸入格式錯誤：{exc.errors()[0].get('msg', str(exc))}",
            ))
            return ValidationResult(passed=False, issues=issues, checks=checks)
    else:
        req_obj = request

    if req_obj.destination != "臺北市":
        issues.append(ValidationIssue(
            code="INVALID_REQUEST",
            severity="error",
            message="目的地僅支援「臺北市」。",
        ))

    if req_obj.start_date < ref_today:
        issues.append(ValidationIssue(
            code="INVALID_REQUEST",
            severity="error",
            message=f"旅遊出發日期（{req_obj.start_date}）不得早於臺北當地今日日期（{ref_today}）。",
        ))

    if not any(p.strip() for p in req_obj.preferences):
        issues.append(ValidationIssue(
            code="INVALID_REQUEST",
            severity="error",
            message="至少須選擇一種旅遊偏好。",
        ))

    if req_obj.weather_override is not None:
        end_date = req_obj.start_date + timedelta(days=req_obj.days - 1)
        if not (req_obj.start_date <= req_obj.weather_override.date <= end_date):
            issues.append(ValidationIssue(
                code="INVALID_REQUEST",
                severity="error",
                message="模擬天氣日期須落在旅遊期間內。",
            ))

    passed = not any(i.severity == "error" for i in issues)
    return ValidationResult(passed=passed, issues=issues, checks=checks)


def _validate_single_option(
    option: PlanOption,
    request: TripRequest,
    issues: list[ValidationIssue],
) -> None:
    opt_id = option.option_id

    expected_dates = [request.start_date + timedelta(days=i) for i in range(request.days)]
    actual_dates = [d.date for d in option.days]
    if actual_dates != expected_dates:
        issues.append(ValidationIssue(
            code="INVALID_REQUEST",
            severity="error",
            message=f"方案 {option.label} 的行程天數或日期與需求不符。",
            option_id=opt_id,
        ))

    seen_attractions: set[str] = set()
    for day in option.days:
        # 每日至少須安排 1 個景點，不允許空白行程通過驗證
        if not day.stops:
            issues.append(ValidationIssue(
                code="NO_FEASIBLE_PLAN",
                severity="error",
                message=f"方案 {option.label} 在 {day.date} 未安排任何景點（每日至少須包含 1 個景點）。",
                option_id=opt_id,
            ))

        if request.weather_override and day.date == request.weather_override.date:
            if day.weather is not None and day.weather.status == "forecast":
                issues.append(ValidationIssue(
                    code="INVALID_REQUEST",
                    severity="error",
                    message=f"{day.date} 為模擬雨天情境，不得標示為真實預報（forecast）。",
                    option_id=opt_id,
                ))

        prev_end = None
        for stop in sorted(day.stops, key=lambda s: (s.start_time, s.end_time)):
            if prev_end is not None and stop.start_time < prev_end:
                issues.append(ValidationIssue(
                    code="TIME_OVERLAP",
                    severity="error",
                    message=(
                        f"{day.date} 景點「{stop.attraction.name}」時間（{stop.start_time.strftime('%H:%M')}）"
                        f"與前一行程結束時間（{prev_end.strftime('%H:%M')}）重疊。"
                    ),
                    option_id=opt_id,
                ))
            prev_end = max(prev_end, stop.end_time) if prev_end is not None else stop.end_time

            attr = stop.attraction
            if attr.id in seen_attractions:
                issues.append(ValidationIssue(
                    code="DUPLICATE_ATTRACTION",
                    severity="error",
                    message=f"景點「{attr.name}」（{attr.id}）在同一方案中重複出現。",
                    option_id=opt_id,
                ))
            seen_attractions.add(attr.id)

            if attr.district not in TAIPEI_DISTRICTS and "臺北" not in attr.address and "台北" not in attr.address:
                issues.append(ValidationIssue(
                    code="INVALID_REQUEST",
                    severity="error",
                    message=f"景點「{attr.name}」不在臺北市範圍內（{attr.district}）。",
                    option_id=opt_id,
                ))

            if not attr.source_url.strip():
                issues.append(ValidationIssue(
                    code="API_ERROR",
                    severity="error",
                    message=f"景點「{attr.name}」缺少資料來源網址。",
                    option_id=opt_id,
                ))

            if attr.latitude is None or attr.longitude is None:
                issues.append(ValidationIssue(
                    code="MISSING_COORDINATES",
                    severity="warning",
                    message=f"景點「{attr.name}」缺少經緯度座標，地圖將略過此標記。",
                    option_id=opt_id,
                ))

            if request.weather_override and day.date == request.weather_override.date and attr.indoor is False:
                issues.append(ValidationIssue(
                    code="OUTDOOR_ON_RAIN_DAY",
                    severity="warning",
                    message=f"{day.date} 為模擬雨天，但仍安排戶外景點「{attr.name}」。",
                    option_id=opt_id,
                ))

    has_unknown_price = any(
        item.price.evidence == "unknown" or item.subtotal_twd is None
        for item in option.cost_items
    )
    if has_unknown_price or option.total_cost_twd is None:
        issues.append(ValidationIssue(
            code="UNKNOWN_PRICE",
            severity="error",
            message=f"方案 {option.label} 包含價格未知（unknown）之項目，無法確認總費用是否符合預算。",
            option_id=opt_id,
        ))

    for item in option.cost_items:
        if item.price.category == "admission" and item.price.unit == "person":
            if item.quantity != request.party_size:
                issues.append(ValidationIssue(
                    code="INVALID_REQUEST",
                    severity="error",
                    message=(
                        f"門票項目「{item.label}」為每人計價，數量應為 {request.party_size} 人，"
                        f"實際為 {item.quantity}。"
                    ),
                    option_id=opt_id,
                ))

    recalc_breakdown, recalc_total, recalc_remaining = summarize_costs(
        option.cost_items, request.budget_twd
    )
    if recalc_breakdown != option.cost_breakdown or recalc_total != option.total_cost_twd:
        issues.append(ValidationIssue(
            code="INVALID_REQUEST",
            severity="error",
            message=f"方案 {option.label} 的分類費用加總與總額不一致。",
            option_id=opt_id,
        ))

    if recalc_total is not None:
        if option.remaining_budget_twd != recalc_remaining:
            issues.append(ValidationIssue(
                code="INVALID_REQUEST",
                severity="error",
                message=f"方案 {option.label} 的預算餘額計算與總預算 NT${request.budget_twd} 不一致。",
                option_id=opt_id,
            ))
        if recalc_total > request.budget_twd:
            deficit = recalc_total - request.budget_twd
            issues.append(ValidationIssue(
                code="OVER_BUDGET",
                severity="error",
                message=(
                    f"方案 {option.label} 預估總費用 NT${recalc_total} 超出整團總預算 "
                    f"NT${request.budget_twd}（超支 NT${deficit}）。"
                ),
                option_id=opt_id,
            ))


def validate_plans(
    response: PlanningResponse,
    request: TripRequest,
    *,
    today: date | None = None,
) -> ValidationResult:
    """驗證規劃結果（雙方案完整度、每日至少一景點、預算、費用重算、時間重疊、重複景點、來源與差異）。"""
    checks = [
        "request",
        "options",
        "days",
        "non_empty_days",
        "budget",
        "costs",
        "time_overlap",
        "duplicates",
        "source",
        "weather",
        "comparison",
    ]
    req_result = validate_request(request, today=today)
    issues: list[ValidationIssue] = list(req_result.issues)

    opt_map = {opt.option_id: opt for opt in response.options}
    if set(opt_map.keys()) != {"economy", "balanced"}:
        issues.append(ValidationIssue(
            code="NO_FEASIBLE_PLAN",
            severity="error",
            message="規劃結果缺少經濟型（economy）或均衡型（balanced）方案。",
        ))

    for opt in response.options:
        _validate_single_option(opt, request, issues)

    if "economy" in opt_map and "balanced" in opt_map:
        econ = opt_map["economy"]
        bal = opt_map["balanced"]
        econ_ids = [s.attraction_id for d in econ.days for s in d.stops]
        bal_ids = [s.attraction_id for d in bal.days for s in d.stops]
        if econ_ids == bal_ids and econ.total_cost_twd == bal.total_cost_twd:
            issues.append(ValidationIssue(
                code="NO_FEASIBLE_PLAN",
                severity="warning",
                message="經濟型與均衡型方案的景點與總費用完全相同，缺乏差異化比較。",
            ))

    passed = not any(i.severity == "error" for i in issues)
    return ValidationResult(passed=passed, issues=issues, checks=checks)
