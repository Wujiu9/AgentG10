from datetime import timedelta, time, datetime, timezone
from core.contracts import (PriceItem,CostLine,CostBreakdown,Stop,DayPlan,PlanOption,Comparison,WeatherInfo,Revision,OptionChange)

CATEGORIES=('admission','transport','food','lodging','other')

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
                prices=evidence.prices.get(a.id)
                if prices is None: prices=[a.admission] if a.admission else []
                tickets=[p for p in prices if p.category=='admission']
                # Ambiguous multiple prices must not be guessed.
                p=tickets[0] if len(tickets)==1 and tickets[0].unit in ('person','group') else PriceItem(category='admission',amount_twd=None,unit='person',evidence='unknown',note='票價缺漏或計價方式不明')
                ref=add(a.name,p,request.party_size if p.unit=='person' else 1)
                start,end=time.fromisoformat(s.start_time),time.fromisoformat(s.end_time)
                duration=(end.hour*60+end.minute)-(start.hour*60+start.minute)
                stops.append(Stop(attraction_id=a.id,attraction=a,start_time=start,end_time=end,duration_minutes=duration,cost_refs=[ref],activity=s.activity))
                if a.opening_hours is None: warnings.append(f'{a.name}：營業時間待確認')
            days.append(DayPlan(date=day,stops=sorted(stops,key=lambda x:x.start_time),weather=weather))
        estimate('food',200 if option.option_id=='economy' else 350,'person',request.party_size*request.days,'每人每日餐費配額')
        estimate('transport',0 if request.transport_mode=='walking' else 80,'person',request.party_size*request.days,'每人每日交通配額，非路線票價')
        estimate('lodging',800,'night',((request.party_size+1)//2)*(request.days-1),'每房每晚估算，兩人一房')
        amounts={}
        for cat in CATEGORIES:
            vals=[x.subtotal_twd for x in costs if x.price.category==cat]; amounts[cat]=None if None in vals else sum(vals)
        total=None if None in amounts.values() else sum(amounts.values())
        plans.append(PlanOption(option_id=option.option_id,label='經濟型' if option.option_id=='economy' else '均衡型',days=sorted(days,key=lambda x:x.date),cost_breakdown=CostBreakdown(**amounts),cost_items=costs,total_cost_twd=total,remaining_budget_twd=None if total is None else request.budget_twd-total,warnings=list(dict.fromkeys(warnings)),strategy_summary=option.summary))
    return plans

def diff(a,b): return None if a is None or b is None else b-a

def compare(plans,summary):
    p={x.option_id:x for x in plans}
    if set(p)!={'economy','balanced'}: return None
    a,b=p['economy'],p['balanced']
    return Comparison(cost_difference_twd=diff(a.total_cost_twd,b.total_cost_twd),category_differences_twd={c:diff(getattr(a.cost_breakdown,c),getattr(b.cost_breakdown,c)) for c in CATEGORIES},summary=summary)

def revision(old,new):
    prev={p.option_id:p for p in old.options}; changes=[]
    for p in new.options:
        q=prev.get(p.option_id)
        if not q: continue
        ids=lambda x:{s.attraction_id for d in x.days for s in d.stops}
        changes.append(OptionChange(option_id=p.option_id,old_total_cost_twd=q.total_cost_twd,new_total_cost_twd=p.total_cost_twd,cost_delta_twd=diff(q.total_cost_twd,p.total_cost_twd),added_attraction_ids=sorted(ids(p)-ids(q)),removed_attraction_ids=sorted(ids(q)-ids(p)),summary='依新條件重新規劃；景點及費用差異由程式計算。'))
    return Revision(previous_request_id=old.request_id,changes=changes)
