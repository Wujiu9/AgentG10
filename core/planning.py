from datetime import timedelta, time, datetime, timezone
from core.contracts import (PriceItem,CostLine,CostBreakdown,Stop,DayPlan,PlanOption,Comparison,WeatherInfo,Revision,OptionChange)

CATEGORIES=('admission','transport','food','lodging','other')
CATEGORY_LABELS=dict(zip(CATEGORIES, ('門票','交通','餐飲','住宿','其他')))

def _money(value):
    return '未確認' if value is None else f'NT${value:,}'

def _strategy_summary(option_id, days, amounts, total, remaining):
    label='經濟型' if option_id=='economy' else '均衡型'
    count=sum(len(d.stops) for d in days)
    detail='、'.join(f'{CATEGORY_LABELS[c]} {_money(amounts[c])}' for c in CATEGORIES)
    return (f'{label}：{len(days)} 天、{count} 個景點停留。'
            f'整團費用：{detail}；總額 {_money(total)}，預算餘額 {_money(remaining)}。'
            '費用依明細計算，估算項目並非即時報價。')

def fixed_cost_lines(request, option_id):
    """Single source for current estimated non-admission charges."""
    return [
        ('food',200 if option_id=='economy' else 350,'person',request.party_size*request.days,'每人每日餐費配額'),
        ('transport',0 if request.transport_mode=='walking' else 80,'person',request.party_size*request.days,'每人每日交通配額，非路線票價'),
        ('lodging',800,'night',((request.party_size+1)//2)*(request.days-1),'每房每晚估算，兩人一房'),
    ]

def admission_price(evidence, attraction):
    """Resolve one usable ticket without letting an inconclusive lookup erase verified evidence."""
    def usable(p):
        return p is not None and p.category=='admission' and p.unit in ('person','group')
    def unknown():
        return PriceItem(category='admission',amount_twd=None,unit='person',evidence='unknown',note='票價缺漏或計價方式不明')

    cached=attraction.admission
    prices=evidence.prices.get(attraction.id)
    if prices is None:
        return cached if usable(cached) else unknown()
    tickets=[p for p in prices if p.category=='admission']
    verified_cache=usable(cached) and cached.evidence=='verified'
    if not tickets:
        return cached if verified_cache else unknown()
    # Multiple admission records or unsupported units are ambiguous, not missing data.
    if len(tickets)!=1 or not usable(tickets[0]):
        return unknown()
    queried=tickets[0]
    if verified_cache and queried.evidence in ('unknown','estimated'):
        return cached
    return queried

def group_admission(price, request):
    return None if price.amount_twd is None else price.amount_twd*(request.party_size if price.unit=='person' else 1)

def budget_limits(request):
    result={}
    for oid in ('economy','balanced'):
        fixed=sum(amount*qty for _,amount,_,qty,_ in fixed_cost_lines(request,oid))
        result[oid]={'fixed_cost_twd':fixed,'admission_cap_twd':request.budget_twd-fixed}
    return result

def budget_feedback(plans, request):
    """Exact computed totals and per-stop group costs, not model arithmetic."""
    result=[]
    for p in plans:
        if p.total_cost_twd is not None and p.total_cost_twd<=request.budget_twd: continue
        result.append({'option_id':p.option_id,'total_cost_twd':p.total_cost_twd,
                       'admission_twd':p.cost_breakdown.admission,
                       'admission_cap_twd':budget_limits(request)[p.option_id]['admission_cap_twd'],
                       'minimum_reduction_twd':None if p.total_cost_twd is None else p.total_cost_twd-request.budget_twd,
                       'stops':[{'day_index':(d.date-request.start_date).days,'id':s.attraction_id,
                                 'group_admission_twd':next((c.subtotal_twd for c in p.cost_items if c.id in s.cost_refs and c.price.category=='admission'),None)} for d in p.days for s in d.stops]})
    return result

def trim_optional_stops(draft, plans, request, evidence):
    """Budget-only deterministic repair; never invent stops or empty a day.

    Work on a deep copy. Remove highest-cost optional stops first, preserving
    every remaining time and activity. Return no repair if any over-budget
    option cannot be fixed using deletions alone.
    """
    repaired=draft.model_copy(deep=True)
    by_id={p.option_id:p for p in plans}
    changes=[]
    for option in repaired.options:
        original=by_id[option.option_id]
        total=original.total_cost_twd
        if total is None:
            return None, []
        if total<=request.budget_twd:
            continue
        before=total
        removed=[]
        while total>request.budget_twd:
            choices=[]
            for di, day in enumerate(option.days):
                if len(day.stops)<=1:
                    continue
                for si, stop in enumerate(day.stops):
                    price=group_admission(admission_price(evidence,evidence.attractions[stop.attraction_id]),request)
                    if price is not None and price>0:
                        choices.append((price,di,si))
            if not choices:
                return None, []
            price,di,si=max(choices,key=lambda x:(x[0],x[1],x[2]))
            day=option.days[di]
            stop=day.stops.pop(si)
            removed.append({'day_index':day.day_index,'id':stop.attraction_id,'group_admission_twd':price})
            total-=price
        changes.append({'option_id':option.option_id,'before_twd':before,
                        'after_twd':total,'removed':removed})
    return (repaired,changes) if changes else (None,[])


def prune_ineligible_rain_revision(draft, request, evidence):
    """Remove only ineligible optional stops; never fill a day with invented data.

    The caller must reassemble and run the full validator. If any day would
    become empty, leave the draft untouched and let the model retry.
    """
    if request.weather_override is None:
        return None, []
    repaired=draft.model_copy(deep=True)
    changes=[]
    for option in repaired.options:
        for day in option.days:
            rain=request.start_date+timedelta(days=day.day_index)==request.weather_override.date
            kept=[]
            for stop in day.stops:
                a=evidence.attractions[stop.attraction_id]
                reasons=[]
                if group_admission(admission_price(evidence,a),request) is None:
                    reasons.append('UNKNOWN_PRICE')
                if rain and a.indoor is not True:
                    reasons.append('RAIN_OUTDOOR')
                if reasons:
                    changes.append({'option_id':option.option_id,'day_index':day.day_index,
                                    'id':a.id,'reasons':reasons})
                else:
                    kept.append(stop)
            if not kept:
                return None, []
            day.stops=kept
    return (repaired,changes) if changes else (None,[])


def assemble(draft,request,evidence):
    plans=[]
    for option in draft.options:
        costs=[]; days=[]; warnings=['餐飲、交通及住宿為暫定估算，非即時報價。']
        def add(label,price,quantity):
            line=CostLine(id=f'cost_{len(costs)+1}',label=label,price=price,quantity=quantity,subtotal_twd=None if price.amount_twd is None else price.amount_twd*quantity)
            costs.append(line); return line.id
        def estimate(category,amount,unit,quantity,note):
            if quantity: add(category,PriceItem(category=category,amount_twd=amount,unit=unit,evidence='estimated',note=note),quantity)
        for d in option.days:
            if not 0 <= d.day_index < request.days: raise ValueError('日期索引錯誤')
            day=request.start_date+timedelta(days=d.day_index)
            weather=evidence.weather.get(day) or WeatherInfo(date=day,condition=None,status='unavailable')
            if request.weather_override and day==request.weather_override.date:
                weather=WeatherInfo(date=day,condition='rain',status='scenario',fetched_at=datetime.now(timezone.utc))
            if weather.status=='unavailable': warnings.append(f'{day}：天氣預報未取得，請行前確認')
            stops=[]
            for s in d.stops:
                a=evidence.attractions[s.attraction_id]
                p=admission_price(evidence,a)
                ref=add(a.name,p,request.party_size if p.unit=='person' else 1)
                start,end=time.fromisoformat(s.start_time),time.fromisoformat(s.end_time)
                duration=(end.hour*60+end.minute)-(start.hour*60+start.minute)
                stops.append(Stop(attraction_id=a.id,attraction=a,start_time=start,end_time=end,duration_minutes=duration,cost_refs=[ref],activity=s.activity))
                if a.opening_hours is None: warnings.append(f'{a.name}：營業時間待確認')
            days.append(DayPlan(date=day,stops=sorted(stops,key=lambda x:x.start_time),weather=weather))
        for line in fixed_cost_lines(request,option.option_id): estimate(*line)
        amounts={}
        for cat in CATEGORIES:
            vals=[x.subtotal_twd for x in costs if x.price.category==cat]; amounts[cat]=None if None in vals else sum(vals)
        total=None if None in amounts.values() else sum(amounts.values())
        plans.append(PlanOption(option_id=option.option_id,label='經濟型' if option.option_id=='economy' else '均衡型',days=sorted(days,key=lambda x:x.date),cost_breakdown=CostBreakdown(**amounts),cost_items=costs,total_cost_twd=total,remaining_budget_twd=None if total is None else request.budget_twd-total,warnings=list(dict.fromkeys(warnings)),strategy_summary=_strategy_summary(option.option_id,days,amounts,total,None if total is None else request.budget_twd-total)))
    return plans

def diff(a,b): return None if a is None or b is None else b-a

def compare(plans,summary):
    p={x.option_id:x for x in plans}
    if set(p)!={'economy','balanced'}: return None
    a,b=p['economy'],p['balanced']
    # Keep the public argument for compatibility, but never expose unverified LLM arithmetic.
    delta=diff(a.total_cost_twd,b.total_cost_twd)
    if delta is None:
        cost_text='至少一個方案總額未確認，暫無法比較費用。'
    elif delta>0:
        cost_text=f'均衡型比經濟型多 {_money(delta)}。'
    elif delta<0:
        cost_text=f'均衡型比經濟型少 {_money(-delta)}。'
    else:
        cost_text='兩方案整團費用相同。'
    ids=lambda p:{s.attraction_id for d in p.days for s in d.stops}
    composition='兩方案景點組合不同。' if ids(a)!=ids(b) else '兩方案使用相同的景點集合。'
    return Comparison(cost_difference_twd=delta,category_differences_twd={c:diff(getattr(a.cost_breakdown,c),getattr(b.cost_breakdown,c)) for c in CATEGORIES},summary=cost_text+composition)

def revision(old,new):
    prev={p.option_id:p for p in old.options}; changes=[]
    for p in new.options:
        q=prev.get(p.option_id)
        if not q: continue
        ids=lambda x:{s.attraction_id for d in x.days for s in d.stops}
        changes.append(OptionChange(option_id=p.option_id,old_total_cost_twd=q.total_cost_twd,new_total_cost_twd=p.total_cost_twd,cost_delta_twd=diff(q.total_cost_twd,p.total_cost_twd),added_attraction_ids=sorted(ids(p)-ids(q)),removed_attraction_ids=sorted(ids(q)-ids(p)),summary='依新條件重新規劃；景點及費用差異由程式計算。'))
    return Revision(previous_request_id=old.request_id,changes=changes)
