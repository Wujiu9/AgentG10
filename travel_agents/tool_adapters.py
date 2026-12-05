from datetime import date
from core.contracts import Attraction, WeatherInfo, PriceItem
from core.tracing import record
import json

MAX_TOOL_CALLS = 45


class Evidence:
    def __init__(self, tools, trace):
        self.tools, self.trace = tools, trace
        self.attractions, self.weather, self.prices = {}, {}, {}
        self.calls = 0
        self.research_ready = False

    def call(self, name, *args, origin="Data Researcher"):
        if self.calls >= MAX_TOOL_CALLS:
            return json.dumps({'error':'TOOL_LIMIT'})
        self.calls += 1
        record(self.trace,origin,'tool_call','started',tool=name)
        try:
            result = getattr(self.tools,name)(*args)
            if name == 'search_attractions':
                result = [Attraction.model_validate(x) for x in result]
                self.attractions.update({x.id:x for x in result})
            elif name == 'get_weather':
                result = WeatherInfo.model_validate(result)
                if result.date != args[0] or result.status == 'scenario':
                    raise ValueError('invalid weather result')
                self.weather[result.date] = result
            else:
                result = [PriceItem.model_validate(x) for x in result]
                self.prices[args[0]] = result
            record(self.trace,origin,'tool_call','success',tool=name)
            return json.dumps([x.model_dump(mode='json') for x in result] if isinstance(result,list) else result.model_dump(mode='json'),ensure_ascii=False)
        except Exception:
            record(self.trace,origin,'tool_call','error','資料工具失敗',name)
            return json.dumps({'error':'API_ERROR'},ensure_ascii=False)

def build_tools(evidence, request):
    from agents import function_tool
    @function_tool
    def search_attractions(preferences: list[str], limit: int) -> str:
        """Search Taipei attractions by preferences; limit 1 to 40."""
        return evidence.call('search_attractions',preferences,max(1,min(limit,40)))
    @function_tool
    def get_weather(travel_date: str) -> str:
        """Query forecast for a trip date (YYYY-MM-DD)."""
        try: d=date.fromisoformat(travel_date)
        except ValueError: return '{"error":"INVALID_DATE"}'
        if not 0 <= (d-request.start_date).days < request.days: return '{"error":"INVALID_DATE"}'
        return evidence.call('get_weather',d,'臺北市')
    @function_tool
    def get_price_info(attraction_id: str) -> str:
        """Retrieve price evidence for an already discovered attraction ID."""
        if attraction_id not in evidence.attractions: return '{"error":"UNKNOWN_ID"}'
        return evidence.call('get_price_info',attraction_id)
    return [search_attractions,get_weather,get_price_info]
