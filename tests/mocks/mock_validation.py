"""Test-only rule implementation; the data teammate owns production validation."""
from datetime import datetime, timedelta, timezone
from core.contracts import TripRequest, PlanningResponse, ValidationResult, ValidationIssue


def validate_request(request: TripRequest) -> ValidationResult:
    issues = []
    if request.start_date < datetime.now(timezone(timedelta(hours=8))).date():
        issues.append(ValidationIssue(code='INVALID_REQUEST', severity='error', message='旅遊日期已過'))
    return ValidationResult(passed=not issues, issues=issues, checks=['date'])


def validate_plans(response: PlanningResponse, request: TripRequest) -> ValidationResult:
    issues = list(validate_request(request).issues)
    expected_dates = [request.start_date+timedelta(days=i) for i in range(request.days)]
    def issue(code, message, option_id=None, severity='error'):
        issues.append(ValidationIssue(code=code, severity=severity, message=message, option_id=option_id))
    if {p.option_id for p in response.options} != {'economy','balanced'}:
        issue('MISSING_OPTIONS', '必須有兩種方案')
    for option in response.options:
        oid = option.option_id
        if [d.date for d in option.days] != expected_dates:
            issue('INVALID_DATES','行程日期不符',oid)
        if option.total_cost_twd is None:
            issue('UNKNOWN_PRICE','總費用未知',oid)
        elif option.total_cost_twd > request.budget_twd:
            issue('OVER_BUDGET','費用超過預算',oid)
        elif option.remaining_budget_twd != request.budget_twd-option.total_cost_twd:
            issue('INVALID_BALANCE','餘額不一致',oid)
        seen = set()
        for day in option.days:
            if not day.stops:
                issue('EMPTY_DAY','當日沒有景點',oid)
            last_end = None
            for stop in sorted(day.stops,key=lambda s:s.start_time):
                if stop.attraction_id in seen:
                    issue('DUPLICATE_ATTRACTION','景點重複',oid)
                seen.add(stop.attraction_id)
                if last_end is not None and stop.start_time < last_end:
                    issue('TIME_OVERLAP','時間重疊',oid)
                last_end = max(last_end, stop.end_time) if last_end else stop.end_time
                if not stop.attraction.source_url:
                    issue('MISSING_SOURCE','缺少來源',oid)
                if stop.attraction.latitude is None or stop.attraction.longitude is None:
                    issue('MISSING_COORDINATES','測試景點無座標',oid,'warning')
                if request.weather_override and day.date == request.weather_override.date and stop.attraction.indoor is not True:
                    issue('RAIN_OUTDOOR','雨天有非室內景點',oid,'warning')
    if len(response.options)==2:
        a,b=response.options
        signature=lambda p: [(d.date, [(s.attraction_id,s.start_time,s.end_time,s.activity) for s in d.stops]) for d in p.days]
        if signature(a)==signature(b) and a.cost_breakdown==b.cost_breakdown:
            issue('IDENTICAL_OPTIONS','兩方案沒有實質差異')
    return ValidationResult(passed=not any(i.severity=='error' for i in issues), issues=issues, checks=['date','budget','time_overlap','duplicates','source','options','weather'])
