# AgentG10 共用介面契約（待三人確認）
依 11/19 規格第 7–9 頁擴充，尚非三人已簽核的正式介面。以 core/contracts.py 與 tests/fixtures 為機器可讀依據。Python 3.11，Pydantic 2。JSON 使用 UTF-8，日期 YYYY-MM-DD、時間本地 HH:MM（序列化可能為 HH:MM:00）、時間戳 ISO 8601 含時區。所有金額為整數 TWD、全團預算。

## 公開函式（下一階段實作，非本包已有功能）
```python
# tools/attractions.py
search_attractions(preferences: list[str], limit: int) -> list[Attraction]
# tools/weather.py
get_weather(date: datetime.date, location: str) -> WeatherInfo
# tools/prices.py
get_price_info(attraction_id: str) -> list[PriceItem]
# validation/rules.py
validate_request(request: TripRequest) -> ValidationResult
validate_plans(response: PlanningResponse, request: TripRequest) -> ValidationResult
# core/facade.py
plan_trip(request: TripRequest) -> PlanningResponse
revise_trip(previous_response: PlanningResponse, new_request: TripRequest) -> PlanningResponse
```
Python 模組間傳 Pydantic 物件，UI 用 `TripRequest.model_validate(dict)` 建立物件；回傳用 `response.model_dump(mode="json")` 轉 dict。工具函式同步，日後 SDK 包裝由核心負責。工具查詢失敗可拋 ToolError(code, 中文訊息)，天氣無資料回 unavailable，票價未知回 unknown/null；空景點列表表示確實查無結果，不是 API 失敗。Facade 捕捉例外回結構化結果，不向 UI 暴露金鑰或 traceback。

## 欄位及語意
- TripRequest：destination 固定臺北市；days 1–3、party_size 1–6、budget_twd 正整數；preferences 多選；transport_mode public_transit_walking / walking / mrt / bus；pace relaxed / normal；weather_override null 或 {date, condition: rain, mode: scenario}。過去日期的檢查由 validate_request 依臺北當地日期執行，避免歷史 JSON 無法讀取。
- Attraction：id 唯一、name/district/address、latitude/longitude 可 null、tags、indoor 可 null、opening_hours 原始文字或 null、admission PriceItem 或 null、source_url、fetched_at。不得猜測缺值。
- WeatherInfo：status forecast / scenario / unavailable；precipitation_probability 為 0–100 百分比或 null；只有 forecast 能提供機率；模擬不得當預報。
- PriceItem：category admission / transport / food / lodging / other；unit person / group / night / item；evidence verified / estimated / unknown；unknown 金額 null；verified 有來源和查閱時間；estimated note 說明假設。
- PlanOption：option_id economy / balanced，label、days、cost_items、cost_breakdown、total_cost_twd、remaining_budget_twd、warnings、strategy_summary。days 為 DayPlan 列表，date、weather、stops；Stop 含 attraction_id 及完整 attraction（地圖與列表使用同一物件）、start_time、end_time、duration_minutes、cost_refs、activity。
- CostLine：id、label、price、quantity（計價單位數）、subtotal_twd；每人按人數乘、每晚住宿按晚數乘（若每人每晚，以明確 note 說明 quantity=人數×晚數，勿重複計價）。cost_refs 僅引用明細，總額只加 cost_items 一次。類別無支出為 0，有未知值則分類和總額為 null，餘額也為 null。分類鍵固定 admission/transport/food/lodging/other。
- Comparison：cost_difference_twd = balanced − economy；category_differences_twd 同方向；未知則 null；summary 解釋差異。
- ValidationResult：passed、issues（code/severity/message/option_id）、checks。error 不得通過；建議代碼 INVALID_REQUEST、OVER_BUDGET、TIME_OVERLAP、DUPLICATE_ATTRACTION、UNKNOWN_PRICE、API_ERROR、NO_FEASIBLE_PLAN。
- TraceEvent：timestamp、agent、action、tool、status、message，只記實際事件，不記私有推理。樣本 trace 為空，不冒充實際執行。
- PlanningResponse：request_id、options 陣列、comparison、validation、trace、status、error_code、message、revision、data_mode。ok 必須有兩套且驗證通過、總額可知且不超支；partial/error 有代碼與中文訊息，可有部分方案或空陣列。revision 含 previous_request_id、changes（每方案舊新總額、差額 new−old、新增/移除景點 ID、summary）。data_mode mock 明確標示測試資料；live 才能用正式資料。

## 責任與待確認
Pydantic 只驗證格式及基本數值一致性，不代替林靖紘的正式規則：日期、人數換算、預算餘額對 request、景點行政區/來源、時間重疊、重複景點、雙方案差異及完整天數仍須驗證。Agent 的候選輸出應先組裝，再交正式驗證；不要在尚未驗證時宣告 ok。正式價格未知不得當 0。
陳書涵可先讀 success/error/revision JSON 製作 UI；林靖紘可直接 import contracts。三人確認欄位及函式簽名後再凍結，修改須同步通知。樣本景點均為虛構且清楚標示 mock，不可展示為真實資料。
技術注意：OpenAI Agents SDK 的 import 名稱是 agents；後續核心實作應避開根目錄同名 Python package 遮蔽 SDK（建議另以 travel_agents/ 命名，須先同步組員）。本包不建立 agents/ 或其他組員的 tools/ui/，也不含 API 金鑰。
