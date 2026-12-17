"""Proposed shared contract. Dates and money serialize to ISO strings and integer TWD."""
from datetime import date, datetime, time
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

Money = Annotated[int, Field(strict=True, ge=0)]
Positive = Annotated[int, Field(strict=True, gt=0)]
OptionId = Literal['economy', 'balanced']
Category = Literal['admission', 'transport', 'food', 'lodging', 'other']

class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid')

class WeatherOverride(Contract):
    date: date
    condition: Literal['rain']
    mode: Literal['scenario'] = 'scenario'

class TripRequest(Contract):
    destination: Literal['臺北市'] = '臺北市'
    start_date: date
    days: Annotated[int, Field(strict=True, ge=1, le=3)]
    party_size: Annotated[int, Field(strict=True, ge=1, le=6)]
    budget_twd: Positive
    preferences: list[str] = Field(default_factory=lambda: ['一般遊覽'], min_length=1)
    transport_mode: Literal['public_transit_walking', 'walking', 'mrt', 'bus'] = 'public_transit_walking'
    pace: Literal['relaxed', 'normal'] = 'normal'
    weather_override: WeatherOverride | None = None

    @model_validator(mode='after')
    def check_override(self):
        if self.weather_override and not 0 <= (self.weather_override.date-self.start_date).days < self.days:
            raise ValueError('模擬天氣日期須在旅遊期間')
        return self

class PriceItem(Contract):
    category: Category
    amount_twd: Money | None
    unit: Literal['person', 'group', 'night', 'item']
    evidence: Literal['verified', 'estimated', 'unknown']
    source_url: str | None = None
    checked_at: datetime | None = None
    note: str = ''

    @model_validator(mode='after')
    def check_evidence(self):
        if (self.amount_twd is None) != (self.evidence == 'unknown'):
            raise ValueError('unknown 必須為 null；其餘須有金額')
        if self.evidence == 'verified' and (not self.source_url or not self.checked_at):
            raise ValueError('verified 須有來源與查閱時間')
        if self.evidence == 'estimated' and not self.note.strip():
            raise ValueError('estimated 須說明估算依據')
        return self

class Attraction(Contract):
    id: str
    name: str
    district: str
    address: str
    latitude: Annotated[float, Field(ge=-90, le=90)] | None
    longitude: Annotated[float, Field(ge=-180, le=180)] | None
    tags: list[str]
    indoor: bool | None
    opening_hours: str | None = None
    admission: PriceItem | None = None
    source_url: str
    fetched_at: datetime

class WeatherInfo(Contract):
    date: date
    condition: str | None
    precipitation_probability: Annotated[float, Field(ge=0, le=100)] | None = None
    status: Literal['forecast', 'scenario', 'unavailable']
    source_url: str | None = None
    fetched_at: datetime | None = None

    @model_validator(mode='after')
    def check_status(self):
        if self.status == 'forecast' and (not self.source_url or not self.fetched_at or not self.condition):
            raise ValueError('forecast 須有天氣、來源與時間')
        if self.status != 'forecast' and self.precipitation_probability is not None:
            raise ValueError('非預報不得提供降雨機率')
        return self

class CostLine(Contract):
    id: str
    label: str
    price: PriceItem
    quantity: Annotated[int, Field(strict=True, ge=1)]
    subtotal_twd: Money | None

    @model_validator(mode='after')
    def check_subtotal(self):
        expected = None if self.price.amount_twd is None else self.price.amount_twd * self.quantity
        if self.subtotal_twd != expected:
            raise ValueError('費用明細乘積不一致')
        return self

class CostBreakdown(Contract):
    admission: Money | None
    transport: Money | None
    food: Money | None
    lodging: Money | None
    other: Money | None

class Stop(Contract):
    attraction_id: str
    attraction: Attraction
    start_time: time
    end_time: time
    duration_minutes: Positive
    cost_refs: list[str] = Field(default_factory=list)
    activity: str = ''

    @model_validator(mode='after')
    def check_stop(self):
        if self.attraction_id != self.attraction.id:
            raise ValueError('景點 ID 不一致')
        a,b = self.start_time,self.end_time
        if any(t.second or t.microsecond or t.tzinfo for t in (a,b)):
            raise ValueError('時間須為本地 HH:MM')
        if (b.hour*60+b.minute)-(a.hour*60+a.minute) != self.duration_minutes:
            raise ValueError('停留時間不一致')
        return self

class DayPlan(Contract):
    date: date
    stops: list[Stop]
    weather: WeatherInfo | None = None

class PlanOption(Contract):
    option_id: OptionId
    label: str
    days: list[DayPlan]
    cost_breakdown: CostBreakdown
    cost_items: list[CostLine]
    total_cost_twd: Money | None
    remaining_budget_twd: int | None
    warnings: list[str] = Field(default_factory=list)
    strategy_summary: str = ''

    @model_validator(mode='after')
    def check_costs(self):
        ids = [x.id for x in self.cost_items]
        if len(ids) != len(set(ids)):
            raise ValueError('費用 ID 重複')
        if any(ref not in ids for day in self.days for stop in day.stops for ref in stop.cost_refs):
            raise ValueError('費用引用不存在')
        for category, amount in self.cost_breakdown.model_dump().items():
            values = [x.subtotal_twd for x in self.cost_items if x.price.category == category]
            expected = None if None in values else sum(values)
            if amount != expected:
                raise ValueError('分類費用不一致: '+category)
        values = list(self.cost_breakdown.model_dump().values())
        expected = None if None in values else sum(values)
        if expected != self.total_cost_twd or (expected is None and self.remaining_budget_twd is not None):
            raise ValueError('總額或預算餘額不一致')
        return self

class Comparison(Contract):
    cost_difference_twd: int | None = None
    category_differences_twd: dict[Category, int | None] = Field(default_factory=dict)
    summary: str

class ValidationIssue(Contract):
    code: str
    severity: Literal['error', 'warning']
    message: str
    option_id: OptionId | None = None

class ValidationResult(Contract):
    passed: bool
    issues: list[ValidationIssue]
    checks: list[str]

    @model_validator(mode='after')
    def check_passed(self):
        if self.passed and any(x.severity == 'error' for x in self.issues):
            raise ValueError('有 error 不得通過驗證')
        return self

class TraceEvent(Contract):
    timestamp: datetime
    agent: str
    action: str
    tool: str | None = None
    status: Literal['started', 'success', 'error', 'partial']
    message: str = ''

class OptionChange(Contract):
    option_id: OptionId
    old_total_cost_twd: Money | None
    new_total_cost_twd: Money | None
    cost_delta_twd: int | None
    added_attraction_ids: list[str] = Field(default_factory=list)
    removed_attraction_ids: list[str] = Field(default_factory=list)
    summary: str

class Revision(Contract):
    previous_request_id: str
    changes: list[OptionChange]

class PlanningResponse(Contract):
    request_id: str
    options: list[PlanOption] = Field(default_factory=list, max_length=2)
    comparison: Comparison | None = None
    validation: ValidationResult
    trace: list[TraceEvent] = Field(default_factory=list)
    status: Literal['ok', 'partial', 'error']
    error_code: str | None = None
    message: str | None = None
    revision: Revision | None = None
    data_mode: Literal['live', 'mock'] = 'live'

    @model_validator(mode='after')
    def check_response(self):
        ids = [x.option_id for x in self.options]
        if len(ids) != len(set(ids)):
            raise ValueError('方案 ID 重複')
        if self.status == 'ok':
            if set(ids) != {'economy','balanced'} or not self.validation.passed or self.comparison is None:
                raise ValueError('ok 須有雙方案、比較與通過驗證')
            if any(x.total_cost_twd is None or x.remaining_budget_twd is None or x.remaining_budget_twd < 0 for x in self.options):
                raise ValueError('ok 不得有未知總額或超支')
        elif not self.error_code or not self.message:
            raise ValueError('partial/error 須提供錯誤代碼與訊息')
        if self.comparison and len(ids)==2:
            plans = {x.option_id:x for x in self.options}
            a,b = plans['economy'],plans['balanced']
            expected = None if a.total_cost_twd is None or b.total_cost_twd is None else b.total_cost_twd-a.total_cost_twd
            if self.comparison.cost_difference_twd != expected:
                raise ValueError('方案差額不一致')
        return self

class ToolError(Exception):
    """Shared exception for external tool failures; facade converts to response."""
    def __init__(self, error_code: str, message: str):
        super().__init__(message)
        self.error_code = error_code
        self.message = message
