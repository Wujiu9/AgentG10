"""Manual, opt-in acceptance runner. No model calls when listing or importing.
Mock data mode still calls a REAL course model when --execute is supplied.
"""
import argparse
import json
import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from core.contracts import PlanningResponse, TripRequest

TAIPEI = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'tests' / 'fixtures' / 'acceptance_cases.json'


def load_cases():
    return json.loads(MANIFEST.read_text(encoding='utf-8'))


def make_request(case, start_date, previous=None):
    fields = {'destination', 'days', 'party_size', 'budget_twd', 'preferences', 'transport_mode', 'pace'}
    values = previous.model_dump() if previous else {'start_date': start_date}
    values.update({k:v for k,v in case.items() if k in fields})
    if 'rain_day' in case:
        values['weather_override'] = {'date': values['start_date'] + timedelta(days=case['rain_day']-1), 'condition':'rain', 'mode':'scenario'}
    return TripRequest.model_validate(values)


def signature(p):
    return ([(d.date, [(s.attraction_id,s.start_time,s.end_time) for s in d.stops]) for d in p.days], p.cost_breakdown.model_dump())


def evaluate(response, request, expected, mode, previous=None):
    r = PlanningResponse.model_validate(response)
    reasons = []
    def check(condition, label):
        if not condition: reasons.append(label)
    check(r.data_mode == mode, '資料模式不符')
    codes = {i.code for i in r.validation.issues if i.severity == 'error'}
    if expected == 'budget_error':
        check(r.status == 'error' and not r.validation.passed, '不足預算不應宣告成功')
        check('OVER_BUDGET' in codes or r.error_code == 'OVER_BUDGET', '尚無明確超預算證據；API/格式錯誤不能算通過')
        return reasons
    check(r.status == 'ok' and r.validation.passed, '未取得通過驗證的方案')
    check({p.option_id for p in r.options} == {'economy','balanced'}, '缺少雙方案')
    for agent in ('Travel Planner','Data Researcher'):
        check(any(e.agent==agent and e.action=='run' and e.status=='success' for e in r.trace), f'缺少 {agent} 成功事件')
    check(any(e.agent=='Travel Planner' and e.action=='delegate' and e.status=='success' for e in r.trace), '缺少真實委派成功事件')
    check(any(e.agent=='Data Researcher' and e.action=='tool_call' and e.tool=='search_attractions' and e.status=='success' for e in r.trace), '缺少研究代理自主景點查詢成功事件（程式補查不算）')
    check(any(e.action=='validate_plans' and e.status=='success' for e in r.trace), '缺少行程驗證成功事件')
    if len(r.options)==2:
        check(signature(r.options[0]) != signature(r.options[1]), '兩方案沒有可量化差異')
    for p in r.options:
        check(p.total_cost_twd is not None and p.total_cost_twd <= request.budget_twd and p.remaining_budget_twd == request.budget_twd-p.total_cost_twd, f'{p.option_id} 費用或餘額不符')
        check([d.date for d in p.days] == [request.start_date+timedelta(days=i) for i in range(request.days)], f'{p.option_id} 日期不符')
        seen = set()
        for d in p.days:
            check(bool(d.stops), f'{p.option_id} 有空白行程日')
            last_end = None
            for s in sorted(d.stops,key=lambda s:s.start_time):
                check(s.attraction_id not in seen, f'{p.option_id} 重複景點')
                seen.add(s.attraction_id)
                check(last_end is None or s.start_time >= last_end, f'{p.option_id} 時間重疊')
                last_end = max(last_end,s.end_time) if last_end else s.end_time
                check(bool(s.attraction.source_url), f'{p.option_id} 缺少景點來源')
            if request.weather_override and d.date == request.weather_override.date:
                check(d.weather is not None and d.weather.status=='scenario' and d.weather.condition=='rain', f'{p.option_id} 雨天情境未正確標示')
                check(all(s.attraction.indoor is True for s in d.stops), f'{p.option_id} 雨天含未確認室內景點')
    if previous is not None:
        check(r.revision is not None and r.revision.previous_request_id==previous.request_id, '未連結舊行程')
        if r.revision:
            check({x.option_id for x in r.revision.changes}=={'economy','balanced'}, '缺少兩方案修改差異')
            old = {p.option_id:p for p in previous.options}
            new = {p.option_id:p for p in r.options}
            for c in r.revision.changes:
                if c.option_id not in old or c.option_id not in new:
                    reasons.append('修改差異引用不存在的方案'); continue
                a,b = old[c.option_id],new[c.option_id]
                ids=lambda p:{s.attraction_id for d in p.days for s in d.stops}
                check(set(c.added_attraction_ids)==ids(b)-ids(a) and set(c.removed_attraction_ids)==ids(a)-ids(b), '景點差異不符')
                if a.total_cost_twd is not None and b.total_cost_twd is not None:
                    check(c.old_total_cost_twd==a.total_cost_twd and c.new_total_cost_twd==b.total_cost_twd and c.cost_delta_twd==b.total_cost_twd-a.total_cost_twd, '費用差異不符')
    return list(dict.fromkeys(reasons))


def execute_case(case, request, mode, previous=None):
    from core.facade import plan_trip, revise_trip
    t = time.perf_counter()
    entry = {'id':case['id'],'title':case['title'],'request':request.model_dump(mode='json'),'expected':case['expected']}
    try:
        r = PlanningResponse.model_validate(revise_trip(previous,request) if previous is not None else plan_trip(request))
        failures = evaluate(r,request,case['expected'],mode,previous)
        review = []
        if previous and case['id']=='R01' and r.status=='ok':
            old={p.option_id:signature(p) for p in previous.options}
            if all(old.get(p.option_id)==signature(p) for p in r.options):
                review.append('降預算後行程未變；需人工確認原方案是否已符合新預算及差異說明。')
        entry.update(result='fail' if failures else ('review' if review else 'pass'), failures=failures, manual_review=review,
                     response_status=r.status, tool_calls=sum(e.action=='tool_call' and e.status=='started' for e in r.trace),
                     planner_attempts=sum(e.agent=='Travel Planner' and e.action=='run' and e.status=='started' for e in r.trace),
                     response=r.model_dump(mode='json'))
    except Exception as exc:
        # Avoid printing or persisting raw exceptions or API headers.
        entry.update(result='fail',failures=['未處理例外：'+type(exc).__name__],response_status=None,tool_calls=None,planner_attempts=None,response=None)
        r=None
    entry['elapsed_seconds']=round(time.perf_counter()-t,3)
    return entry,r


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--case',nargs='+',default=['A01'],help='案例 ID，或 all；預設 A01')
    p.add_argument('--list',action='store_true',help='列出案例，不呼叫 API')
    p.add_argument('--execute',action='store_true',help='明確同意呼叫真實課程模型')
    p.add_argument('--mode',choices=['mock','live'],help='資料工具模式，與模型真實執行不同')
    p.add_argument('--start-date',type=date.fromisoformat,help='起始日，預設臺北當地兩天後')
    p.add_argument('--baseline-report',type=Path,help='僅 mock 修訂案例：重用先前通過的基準報告，不重新呼叫基準模型')
    p.add_argument('--out',type=Path,help='新的 JSON 結果檔（不可覆蓋）')
    args=p.parse_args(argv)
    manifest=load_cases(); normal=manifest['cases']; revisions=manifest['revisions']; cases={c['id']:c for c in normal+revisions}
    if args.list or not args.execute:
        for c in normal+revisions: print(c['id'],c['title'],c['expected'])
        print('未呼叫任何模型；執行需要 --execute、--mode、--out。')
        return 0
    if not args.mode or not args.out: p.error('--execute requires --mode and --out')
    if args.out.exists(): p.error('輸出檔已存在，請指定新檔名')
    if 'all' in args.case and len(args.case)!=1: p.error('all 不可與其他案例併用')
    selected=list(cases) if args.case==['all'] else list(dict.fromkeys(args.case))
    if any(k not in cases for k in selected): p.error('未知案例 ID')
    for k in selected[:]:
        base=cases[k].get('base')
        if base and base not in selected and not args.baseline_report: selected.insert(0,base)
    selected=[k for k in cases if k in selected]
    start=args.start_date or datetime.now(TAIPEI).date()+timedelta(days=2)
    if start<datetime.now(TAIPEI).date(): p.error('起始日不可為過去日期')
    os.environ['TRAVEL_DATA_MODE']=args.mode
    from core.config import course_config
    try: settings=course_config()
    except Exception as exc:
        print('課程模型設定錯誤：'+type(exc).__name__); return 2
    responses={}; requests={}; reused={}
    if args.baseline_report:
        if args.mode!='mock' or any(not cases[k].get('base') for k in selected):
            p.error('--baseline-report 僅支援 mock 模式的修訂案例')
        try:
            saved=json.loads(args.baseline_report.read_text(encoding='utf-8'))
            if (saved['model'],saved['output_mode'],saved['data_mode'],saved['model_execution']) != (settings.model,settings.output_mode,args.mode,'real_course_api'):
                raise ValueError('model or mode mismatch')
            for base in dict.fromkeys(cases[k]['base'] for k in selected):
                matches=[e for e in saved['results'] if e['id']==base and e['result']=='pass']
                if len(matches)!=1: raise ValueError('baseline must have passed')
                entry=matches[0]; q=TripRequest.model_validate(entry['request']); r=PlanningResponse.model_validate(entry['response'])
                if q.start_date<datetime.now(TAIPEI).date() or (args.start_date and q.start_date!=args.start_date):
                    raise ValueError('baseline date mismatch or expired')
                if q!=make_request(cases[base],q.start_date) or evaluate(r,q,cases[base]['expected'],args.mode):
                    raise ValueError('baseline request or validation mismatch')
                responses[base]=r; requests[base]=q
                reused[base]={'request_id':r.request_id,'request':entry['request'],'source_elapsed_seconds':entry['elapsed_seconds']}
        except (OSError,ValueError,KeyError,TypeError) as exc:
            p.error('無法重用基準報告：'+type(exc).__name__)
    report={'started_at':datetime.now(TAIPEI).isoformat(),'model':settings.model,'output_mode':settings.output_mode,'data_mode':args.mode,'model_execution':'real_course_api','selected_cases':selected,'results':[]}
    if reused:
        report['reused_baselines']={'source_report':args.baseline_report.name,'cases':reused}
    args.out.parent.mkdir(parents=True,exist_ok=True)
    # Reserve path before model calls, never overwrite another run.
    with args.out.open('x',encoding='utf-8') as f: json.dump(report,f,ensure_ascii=False,indent=2)
    for k in selected:
        case=cases[k]; base=case.get('base')
        prev=responses.get(base) if base else None
        if base and (prev is None or prev.status!='ok'):
            entry={'id':k,'title':case['title'],'expected':case['expected'],'result':'blocked','failures':['基準案例未成功，未呼叫重新規劃']}; r=None
        else:
            request=make_request(case,start,requests.get(base)); requests[k]=request
            entry,r=execute_case(case,request,args.mode,prev)
        responses[k]=r; report['results'].append(entry)
        report['summary']={s:sum(x['result']==s for x in report['results']) for s in ('pass','fail','review','blocked')}
        report['updated_at']=datetime.now(TAIPEI).isoformat()
        # Atomic replacement of our own result file after each case.
        tmp=args.out.with_name(args.out.name+'.tmp')
        tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8'); tmp.replace(args.out)
        print(k,entry['result'],entry.get('response_status',''),flush=True)
        # Stop on connection/config/SDK errors rather than repeat network requests.
        if r and r.error_code in {'AGENT_ERROR','CONFIG_OR_VALIDATION_ERROR','BACKEND_UNAVAILABLE','BACKEND_ERROR','VALIDATION_ERROR','CONFIG_ERROR'}:
            print('系統級錯誤，停止後續案例。'); break
        if r is None and entry['result']=='fail': break
    report['not_run']=[k for k in selected if k not in {x['id'] for x in report['results']}]
    tmp=args.out.with_name(args.out.name+'.tmp'); tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8'); tmp.replace(args.out)
    print('結果：',args.out,'摘要：',report['summary'],'未執行：',report['not_run'])
    return 0 if not report['not_run'] and all(e['result']=='pass' for e in report['results']) else 1

if __name__=='__main__': raise SystemExit(main())
