"""Public synchronous entry points; mock data requires explicit opt-in."""
import json, os
from types import SimpleNamespace
from uuid import uuid4
from core.contracts import TripRequest, PlanningResponse, ValidationResult, ValidationIssue
from core.tracing import record
from core.feasibility import FeasibilityError
from core.planning import assemble, compare, revision, budget_feedback, trim_optional_stops, prune_ineligible_rain_revision
from travel_agents.tool_adapters import Evidence
from travel_agents.planner_agent import parse_draft, build_planner, run_candidate

def _backend(mode):
    if mode=='mock':
        from tests.mocks import mock_tools, mock_validation
        return mock_tools,mock_validation
    from tools.attractions import search_attractions
    from tools.weather import get_weather
    from tools.prices import get_price_info
    from validation.rules import validate_request, validate_plans
    return SimpleNamespace(search_attractions=search_attractions,get_weather=get_weather,get_price_info=get_price_info),SimpleNamespace(validate_request=validate_request,validate_plans=validate_plans)

def _run(request, previous=None, previous_request=None):
    from dotenv import load_dotenv
    load_dotenv()
    mode=os.getenv('TRAVEL_DATA_MODE','live')
    trace=[]; rid=str(uuid4())
    def error(code,message,validation=None):
        return PlanningResponse(request_id=rid,validation=validation or ValidationResult(passed=False,issues=[ValidationIssue(code=code,severity='error',message=message)],checks=[]),trace=trace,status='error',error_code=code,message=message,data_mode='mock' if mode=='mock' else 'live')
    try:
        request=TripRequest.model_validate(request)
        if previous_request is not None:
            previous_request=TripRequest.model_validate(previous_request)
        if previous is not None:
            previous=PlanningResponse.model_validate(previous)
            if previous.status != 'ok':
                return error('INVALID_PREVIOUS_RESPONSE','請先取得有效的原始行程再重新規劃')
    except Exception: return error('INVALID_REQUEST','輸入資料格式不符')
    if mode not in ('mock','live'): return error('CONFIG_ERROR','TRAVEL_DATA_MODE 必須為 mock 或 live')
    try: tools,validator=_backend(mode)
    except ImportError: return error('BACKEND_UNAVAILABLE','正式資料模組尚未安裝；開發測試可明確設定 mock')
    except Exception: return error('BACKEND_ERROR','資料模組初始化失敗')
    try:
        valid=ValidationResult.model_validate(validator.validate_request(request))
        record(trace,'Validation','validate_request','success' if valid.passed else 'error')
        if not valid.passed: return error('INVALID_REQUEST','旅遊需求未通過驗證',valid)
        from core.config import course_config, build_model
        settings=course_config()
    except Exception: return error('CONFIG_OR_VALIDATION_ERROR','請確認模型設定與輸入驗證模組')
    try:
        from agents import Runner, RunConfig
        config=RunConfig(tracing_disabled=True)
        evidence=Evidence(tools,trace)
        model=build_model(settings)
        planner=build_planner(model,evidence,request,config,output_mode=settings.output_mode)
        prompt='旅遊需求：'+request.model_dump_json()
        if previous: prompt+='\n舊行程：'+json.dumps([{'option_id':p.option_id,'days':[{'date':str(d.date),'stops':[{'id':s.attraction_id,'start':str(s.start_time),'end':str(s.end_time)} for s in d.stops]} for d in p.days],'total_cost_twd':p.total_cost_twd} for p in previous.options],ensure_ascii=False)
        feedback=''; last=None; fallback_used=False
        for attempt in range(3):
            record(trace,'Travel Planner','run','started',f'第 {attempt+1} 次規劃')
            # Transport / SDK failures must not be mistaken for invalid itineraries.
            result=run_candidate(planner,model,evidence,request,config,settings.output_mode,prompt+feedback)
            record(trace,'Travel Planner','run','success')
            try:
                draft=parse_draft(result.final_output)
                plans=assemble(draft,request,evidence)
                for repair_pass in range(3):
                    comparison=compare(plans,draft.summary)
                    candidate=PlanningResponse(request_id=rid,options=plans,comparison=comparison,validation=ValidationResult(passed=False,issues=[],checks=[]),trace=trace,status='partial',error_code='PENDING_VALIDATION',message='候選方案待驗證',data_mode=mode)
                    try:
                        v=ValidationResult.model_validate(validator.validate_plans(candidate,request))
                    except Exception:
                        record(trace,'Validation','validate_plans','error','驗證模組執行或回傳格式異常')
                        return error('VALIDATION_ERROR','行程驗證模組執行或回傳格式異常')
                    # Independent minimum safeguards, including evidence and rain preference.
                    issues=list(v.issues)
                    def issue(code,msg): issues.append(ValidationIssue(code=code,severity='error',message=msg))
                    if not any(e.agent=='Data Researcher' and e.action=='run' and e.status=='success' for e in trace): issue('NO_RESEARCH','缺少成功的研究代理執行')
                    if len(plans)!=2 or {p.option_id for p in plans}!={'economy','balanced'}: issue('MISSING_OPTIONS','缺少雙方案')
                    for p in plans:
                        if p.total_cost_twd is None or p.remaining_budget_twd is None or p.remaining_budget_twd<0: issue('COST_INVALID','費用未知或超預算')
                        if request.weather_override:
                            for d in p.days:
                                if d.date==request.weather_override.date and any(s.attraction.indoor is not True for s in d.stops): issue('RAIN_OUTDOOR','模擬雨天請安排已確認室內景點')
                    v=ValidationResult(passed=v.passed and not any(i.severity=='error' for i in issues),issues=issues,checks=v.checks)
                    record(trace,'Validation','validate_plans','success' if v.passed else 'error',
                           ', '.join(sorted({i.code for i in v.issues if i.severity=='error'})))
                    if v.passed:
                        for p in plans:
                            for i in v.issues:
                                if i.code=='OPENING_HOURS_UNCONFIRMED' and i.option_id==p.option_id and i.message not in p.warnings:
                                    p.warnings.append(i.message)
                        final=PlanningResponse(request_id=rid,options=plans,comparison=comparison,validation=v,trace=trace,status='ok',data_mode=mode)
                        if previous: final.revision=revision(previous,final)
                        return final
                    details=budget_feedback(plans,request)
                    if details:
                        record(trace,'Budget Coordinator','budget_diagnostics','partial',
                               json.dumps(details,ensure_ascii=False,separators=(',',':')))
                    codes={i.code for i in v.issues if i.severity=='error'}
                    # On a rain revision, drop only ineligible optional stops if
                    # every day stays nonempty. All normal validation still applies.
                    if (not repair_pass and previous is not None and request.weather_override
                        and codes & {'UNKNOWN_PRICE','RAIN_OUTDOOR'}
                        and codes <= {'UNKNOWN_PRICE','RAIN_OUTDOOR','COST_INVALID'}):
                        cleaned,changes=prune_ineligible_rain_revision(draft,request,evidence)
                        if cleaned is not None:
                            record(trace,'Constraint Coordinator','prune_ineligible_stops','started',
                                   json.dumps(changes,ensure_ascii=False,separators=(',',':')))
                            repaired_plans=assemble(cleaned,request,evidence)
                            affected={c['option_id'] for c in changes}
                            for p in repaired_plans:
                                if p.option_id in affected:
                                    p.warnings.append('程式移除票價不明或雨天不適合的景點，保留其餘 AI 規劃；請確認減少後的停留數。')
                            draft,plans=cleaned,repaired_plans
                            record(trace,'Constraint Coordinator','prune_ineligible_stops','success','已重算費用，仍須完整驗證')
                            continue
                    # First keep the existing candidate-only budget repair.
                    if (not repair_pass and previous is not None and codes and
                        codes <= {'OVER_BUDGET','COST_INVALID'} and
                        any(p.total_cost_twd is not None and p.total_cost_twd>request.budget_twd for p in previous.options)):
                        trimmed,changes=trim_optional_stops(draft,plans,request,evidence)
                        if trimmed is not None:
                            record(trace,'Budget Coordinator','trim_optional_stops','started',
                                   json.dumps(changes,ensure_ascii=False,separators=(',',':')))
                            repaired_plans=assemble(trimmed,request,evidence)
                            affected={c['option_id'] for c in changes}
                            for p in repaired_plans:
                                if p.option_id in affected:
                                    p.warnings.append('為符合預算，程式移除部分付費景點；其餘 AI 規劃的景點與時間保留。')
                            draft,plans=trimmed,repaired_plans
                            record(trace,'Budget Coordinator','trim_optional_stops','success','已重新計算費用；仍須完整驗證')
                            continue
                    # After two model attempts, a pure budget decrease may reuse
                    # a subset of the original AI itinerary. Never bypass full validation.
                    if (attempt >= 1 and repair_pass < 2 and not fallback_used and
                        previous_request is not None and codes and codes <= {
                            'OVER_BUDGET','COST_INVALID','UNKNOWN_PRICE','CLOSED_DAY',
                            'OUTSIDE_OPENING_HOURS','DUPLICATE_ATTRACTION','TIME_OVERLAP',
                            'RAIN_OUTDOOR'}):
                        from core.budget_revision import is_budget_only, recover_previous_budget
                        if is_budget_only(previous_request,request,previous):
                            fallback_used=True
                            record(trace,'Budget Coordinator','recover_previous_budget','started','模型重新規劃未通過；嘗試保留原 AI 行程的合規停留')
                            recovered,changes=recover_previous_budget(previous,previous_request,request,evidence)
                            if recovered is not None:
                                repaired_plans=assemble(recovered,request,evidence)
                                for p in repaired_plans:
                                    p.warnings.append('模型重新規劃未通過；程式使用原 AI 行程中符合新預算與目前資料的停留重新計價，不新增景點或改動參觀時間。')
                                draft,plans=recovered,repaired_plans
                                record(trace,'Budget Coordinator','recover_previous_budget','success',
                                       json.dumps(changes,ensure_ascii=False,separators=(',',':'))+'；候選修復完成，仍須完整驗證')
                                continue
                            record(trace,'Budget Coordinator','recover_previous_budget','partial','原行程無法以保留停留的方式修復；仍需模型重新規劃')
                    break
                last=v
                repair=budget_feedback(plans,request)
                feedback='\n請修正上一份候選：'+draft.model_dump_json()+'\n驗證結果：'+v.model_dump_json()+'\n請同時修正全部錯誤，不只最後一個。優先保留仍合法且符合預算的停留；依最新方案及日期可選清單確認每日至少一個、同方案跨日不重複，最後核對整團門票加總及完整營業時段。'
                if request.weather_override:
                    invalid=[]
                    for opt in draft.options:
                        for day in opt.days:
                            if day.day_index!=(request.weather_override.date-request.start_date).days:
                                continue
                            for stop in day.stops:
                                a=evidence.attractions[stop.attraction_id]
                                if a.indoor is not True:
                                    invalid.append({'option_id':opt.option_id,'day_index':day.day_index,'id':a.id})
                    feedback+='\\n模擬雨天不合格停留（必須移除或換為當日 allowed_ids_by_option_day 對應方案的景點）：'+json.dumps(invalid,ensure_ascii=False)
                if repair:
                    feedback+='\nPython 實算超預算或未知費用的方案（不是估計）：'+json.dumps(repair,ensure_ascii=False,separators=(',',':'))+'\n只修正不合格方案的超支或未知票價：依 group_admission_twd 選免費或較低價替代，至少減少 minimum_reduction_twd，必要時刪除多餘景點；保留其他可行內容並重新輸出完整雙方案。'
            except (ValueError, KeyError):
                record(trace,'Travel Planner','assemble','error','候選格式或景點證據不符')
                last=ValidationResult(passed=False,issues=[ValidationIssue(code='INVALID_DRAFT',severity='error',message='候選格式或景點證據不符')],checks=[])
                feedback='\n候選格式或景點 ID 不符，請依實際工具資料修正。'
        return error('NO_FEASIBLE_PLAN','三次規劃仍未取得符合限制的雙方案',last)
    except FeasibilityError as exc:
        record(trace,'Travel Planner','run','error',exc.code)
        return error(exc.code,exc.message)
    except Exception as exc:
        # Do not include raw provider errors, headers or prompts in trace.
        kind=type(exc).__name__
        status=getattr(exc,'status_code',None)
        detail=kind+(f' HTTP {status}' if isinstance(status,int) else '')
        record(trace,'Travel Planner','run','error',detail)
        return error('AGENT_ERROR','課程模型或 SDK 執行失敗：'+detail)

def plan_trip(request: TripRequest) -> PlanningResponse:
    return _run(request)

def revise_trip(previous_response: PlanningResponse,new_request: TripRequest, *, previous_request: TripRequest | None = None) -> PlanningResponse:
    return _run(new_request,previous_response,previous_request)
