"""Necessary (not sufficient) conditions for planning with collected evidence."""
from core.planning import admission_price, group_admission, budget_limits


class FeasibilityError(Exception):
    """An expected planning limitation, not a model/SDK exception."""
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def assess_evidence(evidence, request):
    """A lower bound: one distinct stop per day, one confirmed indoor stop
    for the optional scenario day. Options may reuse each other's stops.
    This does not prove availability, route, preference or two distinct plans.
    """
    known = []
    for a in evidence.attractions.values():
        price = group_admission(admission_price(evidence, a), request)
        if price is not None:
            known.append((price, a.id, a.indoor is True))
    known.sort()
    indoor = [row for row in known if row[2]]
    needs_indoor = request.weather_override is not None
    minimum = None
    if len(known) >= request.days and (not needs_indoor or indoor):
        if needs_indoor:
            first = indoor[0]
            minimum = first[0] + sum(row[0] for row in [r for r in known if r[1] != first[1]][:request.days-1])
        else:
            minimum = sum(row[0] for row in known[:request.days])
    limits = budget_limits(request)
    report = {
        'candidate_count': len(evidence.attractions), 'known_price_count': len(known),
        'known_indoor_count': len(indoor), 'required_distinct_stops': request.days,
        'requires_indoor_stop': needs_indoor, 'minimum_group_admission_twd': minimum,
        'budget_twd': request.budget_twd, 'budget_limits': limits,
        'minimum_total_twd': {oid: None if minimum is None else b['fixed_cost_twd']+minimum for oid,b in limits.items()},
    }
    if any(b['admission_cap_twd'] < 0 for b in limits.values()):
        report.update(code='OVER_BUDGET', message=f'依目前費用估算，雙方案至少須有 NT${max(b["fixed_cost_twd"] for b in limits.values()):,} 固定費用；整團預算不足。')
    elif minimum is None:
        report.update(code='DATA_INSUFFICIENT', message=f'目前已取得 {len(known)} 個票價可計算的景點（確認室內 {len(indoor)} 個），每套方案至少需要 {request.days} 個不重複景點'+('，雨天至少需一個確認室內景點' if needs_indoor else '')+'。現有資料不足，請調整條件或稍後重試。')
    elif any(minimum > b['admission_cap_twd'] for b in limits.values()):
        report.update(code='CANDIDATE_BUDGET_INSUFFICIENT', message=f'現有已知票價景點的最低整團門票為 NT${minimum:,}，加上固定費用後至少一套方案超預算；不代表臺北市不存在更便宜的景點。')
    else:
        report.update(code=None, message='候選資料符合最低規劃條件；仍須生成及完整驗證。')
    return report
