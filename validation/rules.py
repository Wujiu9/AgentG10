"""Validation rules for TripRequest and PlanningResponse."""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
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

_WEEKDAY_CHARS = {
    "一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6,
}
_WEEKDAY_ZH = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
_CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_SUB_FACILITY_HEADERS = ("教育中心", "服務中心", "辦事處", "售票口", "服務台", "小賣所")

_CLOSED_TRAILER_PAT = re.compile(
    r"(?:(?:每)?(?:週|周|星期|禮拜)[一二三四五六日天]"
    r"(?:[、,，:：及與和暨\s]|(?:每)?(?:週|周|星期|禮拜)?[一二三四五六日天]|"
    r"除夕|春節|農曆(?:春節|除夕|新年|年節)|初一|初二|端午節?|中秋節?|清明節?|國定假日|例假日|特殊日|每年)*?"
    r")(?:為)?(?:休館日?|公休日?|休息日?|休園日?|不開放)"
)
_CLOSED_HEADER_PAT = re.compile(
    r"(?:休館時間|休館日|公休日|休園日)\s*[:：]\s*([^。\n]+)"
)
_TIME_TOKEN_PAT = (
    r"(?:(上午|早上|清晨|凌晨|中午|下午|傍晚|晚上|晚間)\s*)?"
    r"(?:(\d{1,2})\s*[:：]\s*(\d{2})"
    r"|(\d{1,2}|[零〇一二兩三四五六七八九十]{1,3})\s*[時點](?:\s*(\d{1,2}|[零〇一二兩三四五六七八九十]{1,3})\s*分?|\s*(半))?)"
)
_TIME_RANGE_PAT = re.compile(
    _TIME_TOKEN_PAT
    + r"\s*(?:起|開館)?\s*(?:-|~|～|至|到|–|—)\s*"
    + _TIME_TOKEN_PAT
)


def _to_minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _parse_num_token(raw: str | None) -> int | None:
    if not raw:
        return None
    s = raw.strip()
    if s.isdigit():
        return int(s)
    if s == "十":
        return 10
    if "十" in s:
        parts = s.split("十", 1)
        tens = _CN_DIGITS.get(parts[0], 1) if parts[0] else 1
        ones = _CN_DIGITS.get(parts[1], 0) if parts[1] else 0
        return tens * 10 + ones
    if len(s) == 1 and s in _CN_DIGITS:
        return _CN_DIGITS[s]
    return None


def _resolve_time_token(
    period: str | None,
    hh_colon: str | None,
    mm_colon: str | None,
    hh_zh: str | None,
    mm_zh: str | None,
    half_zh: str | None,
    *,
    is_end: bool = False,
) -> int | None:
    if hh_colon is not None:
        h = int(hh_colon)
        m = int(mm_colon or 0)
    else:
        h_parsed = _parse_num_token(hh_zh)
        if h_parsed is None:
            return None
        h = h_parsed
        if half_zh:
            m = 30
        elif mm_zh:
            m_parsed = _parse_num_token(mm_zh)
            m = m_parsed if m_parsed is not None else 0
        else:
            m = 0

    if period in ("下午", "傍晚", "晚上", "晚間") and 1 <= h <= 11:
        h += 12
    elif period == "中午" and 1 <= h <= 11:
        h += 12
    elif period == "凌晨" and h == 0 and is_end:
        return 1440
    elif period == "凌晨" and h == 12:
        h = 24 if is_end else 0

    if h == 24 and m == 0:
        return 1440
    if 0 <= h <= 23 and 0 <= m <= 59:
        return h * 60 + m
    return None


def _expand_weekday_range(start_ch: str, end_ch: str) -> set[int]:
    s, e = _WEEKDAY_CHARS[start_ch], _WEEKDAY_CHARS[end_ch]
    if s <= e:
        return set(range(s, e + 1))
    return set(range(s, 7)) | set(range(0, e + 1))


def _extract_time_ranges(text: str) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    for m in _TIME_RANGE_PAT.finditer(text):
        s_min = _resolve_time_token(m.group(1), m.group(2), m.group(3), m.group(4), m.group(5), m.group(6), is_end=False)
        e_min = _resolve_time_token(m.group(7), m.group(8), m.group(9), m.group(10), m.group(11), m.group(12), is_end=True)
        if s_min is None or e_min is None:
            continue
        if e_min == 0 and s_min > 0:
            e_min = 1440
        elif e_min < s_min:
            e_min = 1440
        ranges.append((s_min, e_min))
    return ranges


def _extract_closed_weekdays(text: str) -> set[int]:
    closed: set[int] = set()
    # 先移除【教育中心】等附屬設施區塊的休館註記，避免誤判整個園區休館
    filtered = text
    if "【" in text:
        blocks = re.split(r"(?=【[^】]+】)", text)
        kept_blocks = []
        for b in blocks:
            hdr = re.match(r"【([^】]+)】", b.strip())
            if hdr and any(sub in hdr.group(1) for sub in _SUB_FACILITY_HEADERS):
                continue
            kept_blocks.append(b)
        if kept_blocks:
            filtered = " ".join(kept_blocks)

    for m in _CLOSED_TRAILER_PAT.finditer(filtered):
        chunk = m.group(0)
        for wm in re.finditer(r"(?:週|周|星期|禮拜)?([一二三四五六日天])", chunk):
            start_idx = wm.start()
            if start_idx > 0 and chunk[start_idx - 1] == "初":
                continue
            closed.add(_WEEKDAY_CHARS[wm.group(1)])

    for m in _CLOSED_HEADER_PAT.finditer(filtered):
        chunk = m.group(1)
        for wm in re.finditer(r"(?:每)?(?:週|周|星期|禮拜)([一二三四五六日天])", chunk):
            closed.add(_WEEKDAY_CHARS[wm.group(1)])

    return closed


def _strip_closed_clauses(segment: str) -> str:
    cleaned = _CLOSED_TRAILER_PAT.sub("", segment)
    cleaned = _CLOSED_HEADER_PAT.sub("", cleaned)
    return cleaned


def _extract_segment_weekdays(segment: str) -> set[int] | None:
    cleaned = _strip_closed_clauses(segment)
    if any(k in cleaned for k in ("每日", "每天", "全週", "全年無休")):
        range_pat = re.compile(
            r"(?:週|周|星期|禮拜)([一二三四五六日天])\s*(?:至|到|~|～|-|–)\s*(?:週|周|星期|禮拜)?([一二三四五六日天])"
        )
        m_range = range_pat.search(cleaned)
        if m_range:
            return _expand_weekday_range(m_range.group(1), m_range.group(2))
        return set(range(7))

    days: set[int] = set()
    range_pat = re.compile(
        r"(?:週|周|星期|禮拜)([一二三四五六日天])\s*(?:至|到|~|～|-|–)\s*(?:週|周|星期|禮拜)?([一二三四五六日天])"
    )
    for m in range_pat.finditer(cleaned):
        days.update(_expand_weekday_range(m.group(1), m.group(2)))

    cleaned_no_range = range_pat.sub("", cleaned)
    for m in re.finditer(r"(?:週|周|星期|禮拜)([一二三四五六日天])", cleaned_no_range):
        days.add(_WEEKDAY_CHARS[m.group(1)])

    if not days:
        if any(k in cleaned for k in ("非假日", "平日")):
            days.update(range(0, 5))
        if any(k in cleaned.replace("非假日", "") for k in ("假日", "週末", "周末")):
            days.update({5, 6})

    return days if days else None


def _split_opening_segments(text: str) -> list[str]:
    """將常見營業時間字串拆成獨立的「星期＋時段」段落。"""
    coarse = [s.strip() for s in re.split(r"[;；\n,，/]+", text) if s.strip()]
    segments: list[str] = []
    inline_day_split = re.compile(
        r"(?<![至到~～\-–])\s+(?=(?:每)?(?:星期|週|周|禮拜)[一二三四五六日天](?:\s*[:：]|\s*(?:至|到|~|～|-|–|\d|休息|休館|公休))|平日|非假日|假\s*日)"
    )
    for part in coarse:
        subparts = [p.strip() for p in inline_day_split.split(part) if p.strip()]
        segments.extend(subparts)
    return segments


def check_opening_hours(
    opening_hours: str | None,
    visit_date: date,
    start_time: time,
    end_time: time,
) -> tuple[str | None, str | None]:
    """檢查參觀日期與時段是否符合營業時間。
    回傳 (issue_code, reason)；已知時段符合則回傳 (None, None)。
    缺少資料或特定複合格式回傳 OPENING_HOURS_UNCONFIRMED（警告）。
    """
    if not opening_hours or not opening_hours.strip():
        return "OPENING_HOURS_UNCONFIRMED", "缺少營業時間資料"

    text = re.sub(r"假\s+日", "假日", opening_hours.strip())
    # The observation deck and the airport itself have different hours.
    # Do not use the latter to validate a visit to the former.
    if "機場開放時間" in text and _extract_time_ranges(text.split("機場開放時間", 1)[0]):
        text = text.split("機場開放時間", 1)[0].strip()
    # These descriptions combine distinct areas or seasonal schedules. Without
    # a selected facility / season-specific rule, a union of ranges is unsafe.
    if any(k in text for k in ("園區內-", "夏令時間", "冬令時間", "夏季期間", "非夏季期間", "●", "售票口與服務台")):
        return "OPENING_HOURS_UNCONFIRMED", "不同區域或季節的營業時間需另行確認"

    weekday = visit_date.weekday()
    weekday_label = _WEEKDAY_ZH[weekday]

    # 1. 先檢查是否明確標示休館日
    closed_days = _extract_closed_weekdays(text)
    if weekday in closed_days:
        return "CLOSED_DAY", f"{visit_date}（{weekday_label}）為休館日"

    # 2. 過濾附屬設施區塊（若主園區另有明確開放時間）
    working_text = text
    if "【" in text:
        blocks = re.split(r"(?=【[^】]+】)", text)
        kept = [
            b for b in blocks
            if not (re.match(r"【([^】]+)】", b.strip()) and any(sub in re.match(r"【([^】]+)】", b.strip()).group(1) for sub in _SUB_FACILITY_HEADERS))
        ]
        if kept and _extract_time_ranges(" ".join(kept)):
            working_text = " ".join(kept)

    # 3. 解析各時段段落
    segments = _split_opening_segments(working_text)
    day_ranges: list[tuple[int, int]] = []
    explicit_open_days: set[int] = set()
    has_weekday_qualified_segment = False

    for seg in segments:
        seg_ranges = _extract_time_ranges(seg)
        # Full-day opening applies only to its own segment; never short-circuit
        # a weekly closure or treat a 24-hour sub-area as the whole attraction.
        if not seg_ranges and re.fullmatch(
            r"(?:其餘|其他)?\s*(?:(?:每)?(?:週|周|星期|禮拜)[一二三四五六日天]"
            r"(?:\s*(?:至|到|~|～|-|–)\s*(?:週|周|星期|禮拜)?[一二三四五六日天])?"
            r"|每日|每天|平日|非假日|假日|週末|周末)?\s*"
            r"(?:24\s*小時(?:開放)?|全天候(?:開放)?|全日開放|全天(?:開放)?)",
            _strip_closed_clauses(seg).strip(),
        ):
            seg_ranges = [(0, 1440)]
        seg_days = _extract_segment_weekdays(seg)
        if not seg_ranges:
            continue
        if seg_days is not None:
            has_weekday_qualified_segment = True
            explicit_open_days.update(seg_days)
            if weekday in seg_days:
                day_ranges.extend(seg_ranges)
        else:
            day_ranges.extend(seg_ranges)

    if has_weekday_qualified_segment and not day_ranges and weekday not in explicit_open_days:
        return "CLOSED_DAY", f"{visit_date}（{weekday_label}）非開放日"

    if not day_ranges:
        return "OPENING_HOURS_UNCONFIRMED", "營業時間文字無法確認完整參觀時段"

    s_min = _to_minutes(start_time)
    e_min = _to_minutes(end_time)
    if not any(open_m <= s_min and e_min <= close_m for open_m, close_m in day_ranges):
        return (
            "OUTSIDE_OPENING_HOURS",
            f"參觀時段 {start_time.strftime('%H:%M')}-{end_time.strftime('%H:%M')} 超出營業時間",
        )

    return None, None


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

            oh_code, _oh_reason = check_opening_hours(
                attr.opening_hours, day.date, stop.start_time, stop.end_time
            )
            if oh_code == "CLOSED_DAY":
                issues.append(ValidationIssue(
                    code="CLOSED_DAY",
                    severity="error",
                    message=(
                        f"{day.date}（{_WEEKDAY_ZH[day.date.weekday()]}）為景點「{attr.name}」休館日"
                        f"（營業時間：{attr.opening_hours}），請改排其他日期或替換景點。"
                    ),
                    option_id=opt_id,
                ))
            elif oh_code == "OUTSIDE_OPENING_HOURS":
                issues.append(ValidationIssue(
                    code="OUTSIDE_OPENING_HOURS",
                    severity="error",
                    message=(
                        f"{day.date} 景點「{attr.name}」安排時間"
                        f"（{stop.start_time.strftime('%H:%M')}-{stop.end_time.strftime('%H:%M')}）"
                        f"超出營業時間（{attr.opening_hours}），請調整參觀時段。"
                    ),
                    option_id=opt_id,
                ))

            elif oh_code == "OPENING_HOURS_UNCONFIRMED":
                issues.append(ValidationIssue(
                    code=oh_code,
                    severity="warning",
                    message=f"{day.date} 景點「{attr.name}」：{_oh_reason}，請行前確認。",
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
    """驗證規劃結果（雙方案完整度、每日至少一景點、預算、費用重算、時間重疊、營業時間、重複景點、來源與差異）。"""
    checks = [
        "request",
        "options",
        "days",
        "non_empty_days",
        "budget",
        "costs",
        "time_overlap",
        "opening_hours",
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
