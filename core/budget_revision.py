"""Bounded recovery from an unsuccessful pure-budget revision.

Reuse only previously validated AI-selected stops, on their original dates and
at their original times. All costs and weather come from the current evidence.
This is a deterministic repair, not a fresh Agent itinerary.
"""
from datetime import timedelta

from core.planning import admission_price, group_admission, budget_limits
from travel_agents.planner_agent import Draft, DraftOption, DraftDay, DraftStop
from validation.rules import check_opening_hours


def is_budget_only(previous_request, request, previous):
    if previous_request is None or previous is None or previous.status != 'ok' or not previous.validation.passed:
        return False
    if request.budget_twd >= previous_request.budget_twd:
        return False
    if previous_request.model_dump(exclude={'budget_twd'}) != request.model_dump(exclude={'budget_twd'}):
        return False
    # Require a consistent baseline, not an unrelated successful response.
    return all(p.total_cost_twd is not None and p.remaining_budget_twd is not None
               and p.total_cost_twd + p.remaining_budget_twd == previous_request.budget_twd
               for p in previous.options)


def recover_previous_budget(previous, previous_request, request, evidence):
    """Return a deletion-only draft or no recovery; never invent a replacement.

    First reserve the cheapest eligible old stop per day, then keep as many
    other eligible old stops as affordable (cheapest first). Prior stops are
    distinct and non-overlapping; check those properties independently too.
    The full existing validator must still approve the assembled response.
    """
    if not is_budget_only(previous_request, request, previous):
        return None, []
    limits = budget_limits(request)
    expected_dates = [request.start_date + timedelta(days=i) for i in range(request.days)]
    options, changes = [], []
    for option in previous.options:
        if [d.date for d in option.days] != expected_dates:
            return None, []
        cap = limits[option.option_id]['admission_cap_twd']
        if cap < 0:
            return None, []
        eligible, removed, seen = [], [], set()
        for i, day in enumerate(option.days):
            rows = []
            last_end = None
            for j, s in enumerate(sorted(day.stops, key=lambda s: s.start_time)):
                aid = s.attraction_id
                # A corrupted baseline must not serve as a recovery source.
                if aid in seen or (last_end is not None and s.start_time < last_end):
                    return None, []
                seen.add(aid)
                last_end = s.end_time
                a = evidence.attractions.get(aid)
                reason = None
                price = None
                if a is None or not a.source_url.strip():
                    reason = 'MISSING_CURRENT_EVIDENCE'
                else:
                    price = group_admission(admission_price(evidence, a), request)
                    if price is None:
                        reason = 'UNKNOWN_PRICE'
                    elif price > cap:
                        reason = 'INDIVIDUAL_TICKET_OVER_CAP'
                    elif request.weather_override and day.date == request.weather_override.date and a.indoor is not True:
                        reason = 'RAIN_OUTDOOR'
                    else:
                        code, _ = check_opening_hours(a.opening_hours, day.date, s.start_time, s.end_time)
                        if code in {'CLOSED_DAY', 'OUTSIDE_OPENING_HOURS'}:
                            reason = code
                if reason:
                    removed.append({'day_index': i, 'id': aid, 'reason': reason})
                else:
                    rows.append((price, i, j, s))
            if not rows:
                return None, []
            eligible.append(rows)
        # All old IDs are distinct, so the cheapest per day is an exact lower bound.
        reserved = [min(rows, key=lambda r: (r[0], r[2])) for rows in eligible]
        total = sum(r[0] for r in reserved)
        if total > cap:
            return None, []
        keep = {(r[1], r[2]) for r in reserved}
        extras = sorted((r for rows in eligible for r in rows if (r[1], r[2]) not in keep),
                        key=lambda r: (r[0], r[1], r[2]))
        for price, i, j, s in extras:
            if total + price <= cap:
                keep.add((i, j))
                total += price
            else:
                removed.append({'day_index': i, 'id': s.attraction_id, 'reason': 'CUMULATIVE_TICKET_OVER_CAP'})
        days = [DraftDay(day_index=i, stops=[DraftStop(attraction_id=s.attraction_id,
                    start_time=s.start_time.strftime('%H:%M'), end_time=s.end_time.strftime('%H:%M'), activity=s.activity)
                    for _, _, j, s in rows if (i, j) in keep]) for i, rows in enumerate(eligible)]
        options.append(DraftOption(option_id=option.option_id, days=days, summary='保留原 AI 行程的合規停留'))
        changes.append({'option_id': option.option_id, 'removed': removed,
                        'group_admission_twd': total, 'admission_cap_twd': cap})
    return Draft(options=options, summary='原 AI 行程的預算降級修復'), changes
