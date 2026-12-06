"""Necessary (not sufficient) conditions for planning with collected evidence."""
from datetime import timedelta, time
from core.planning import admission_price, group_admission, budget_limits


class FeasibilityError(Exception):
    """An expected planning limitation, not a model/SDK exception."""
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def eligible_on_day(attraction, request, day_index):
    """Only reject known closure or the explicit indoor-only rain scenario.

    The shared validator's CLOSED_DAY result is independent of visit time.
    The probe time is NOT an actual suggested visit; ignore OUTSIDE_OPENING_HOURS
    and unknown hours here. Actual start/end times still need full validation.
    """
    from validation.rules import check_opening_hours
    day = request.start_date + timedelta(days=day_index)
    if request.weather_override and day == request.weather_override.date and attraction.indoor is not True:
        return False
    code, _ = check_opening_hours(attraction.opening_hours, day, time(12), time(12, 1))
    return code != 'CLOSED_DAY'


def minimum_distinct_admission(known, request):
    """Minimum ticket cost of one distinct eligible attraction per date.

    Bitmask DP: each attraction can be assigned to at most one date. With at
    most three days this is O(N * days * 2**days), not itinerary generation.
    """
    costs = {0: 0}
    for price, attraction in known:
        days = [i for i in range(request.days) if eligible_on_day(attraction, request, i)]
        updated = dict(costs)
        for mask, cost in costs.items():
            for i in days:
                if mask & (1 << i):
                    continue
                target = mask | (1 << i)
                amount = cost + price
                if target not in updated or amount < updated[target]:
                    updated[target] = amount
        costs = updated
    return costs.get((1 << request.days) - 1)


def assess_evidence(evidence, request):
    """Necessary lower bound, not proof of a complete itinerary or dual-plan diversity."""
    known = []
    for a in evidence.attractions.values():
        price = group_admission(admission_price(evidence, a), request)
        if price is not None:
            known.append((price, a))
    indoor = [row for row in known if row[1].indoor is True]
    needs_indoor = request.weather_override is not None
    minimum = minimum_distinct_admission(known, request)
    limits = budget_limits(request)
    report = {
        'candidate_count': len(evidence.attractions), 'known_price_count': len(known),
        'known_indoor_count': len(indoor), 'required_distinct_stops': request.days,
        'eligible_counts_by_day': [sum(eligible_on_day(a, request, i) for _, a in known) for i in range(request.days)],
        'requires_indoor_stop': needs_indoor, 'minimum_group_admission_twd': minimum,
        'budget_twd': request.budget_twd, 'budget_limits': limits,
        'minimum_total_twd': {oid: None if minimum is None else b['fixed_cost_twd']+minimum for oid,b in limits.items()},
    }
    if any(b['admission_cap_twd'] < 0 for b in limits.values()):
        report.update(code='OVER_BUDGET', message=f'依目前費用估算，雙方案至少須有 NT${max(b["fixed_cost_twd"] for b in limits.values()):,} 固定費用；整團預算不足。')
    elif minimum is None:
        report.update(code='DATA_INSUFFICIENT', message=f'目前已取得 {len(known)} 個票價可計算的景點（確認室內 {len(indoor)} 個），每套方案至少需要 {request.days} 個不重複景點'+('，雨天至少需一個確認室內景點' if needs_indoor else '')+'，且須避開已知休館日。現有資料不足或無法分配不重複景點至各日，請調整條件或稍後重試。')
    elif any(minimum > b['admission_cap_twd'] for b in limits.values()):
        report.update(code='CANDIDATE_BUDGET_INSUFFICIENT', message=f'現有已知票價景點的最低整團門票為 NT${minimum:,}，加上固定費用後至少一套方案超預算；不代表臺北市不存在更便宜的景點。')
    else:
        report.update(code=None, message='候選資料符合最低規劃條件；仍須生成及完整驗證。')
    return report
