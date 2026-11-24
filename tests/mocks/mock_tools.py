"""Deterministic test tools matching the proposed shared interface."""
from datetime import date, datetime, timezone, timedelta
from core.contracts import Attraction, PriceItem, WeatherInfo, ToolError

STAMP = datetime(2026, 11, 24, 12, tzinfo=timezone(timedelta(hours=8)))
SOURCE = 'https://example.invalid/mock'


def _price(index):
    if index == 20:
        return PriceItem(category='admission', amount_twd=None, unit='person', evidence='unknown', note='虛構測試：票價未知')
    return PriceItem(category='admission', amount_twd=0 if index <= 8 else 50 + 25 * (index % 5), unit='person', evidence='estimated', note='虛構測試票價，非官方價格')


def search_attractions(preferences: list[str], limit: int) -> list[Attraction]:
    if type(limit) is not int or limit < 1:
        raise ToolError('INVALID_LIMIT', '候選數量必須為正整數')
    result = []
    for i in range(1, 21):
        indoor = i % 2 == 0
        tags = [['歷史文化', '文化'], ['美食'], ['藝術', '文化'], ['自然']][(i-1)%4] + ['室內' if indoor else '戶外']
        result.append(Attraction(id=f'mock_{i:02}', name=f'虛構測試景點 {i:02}', district='中正區', address='虛構地址，不可導航', latitude=None, longitude=None, tags=tags, indoor=indoor, opening_hours=None, admission=_price(i), source_url=SOURCE, fetched_at=STAMP))
    result.sort(key=lambda a: -len(set(a.tags) & set(preferences)))
    return result[:limit]


def get_weather(date: date, location: str) -> WeatherInfo:
    # No invented forecast. Scenarios are applied by the planner separately.
    if location != '臺北市':
        raise ToolError('INVALID_LOCATION', '僅支援臺北市')
    return WeatherInfo(date=date, condition=None, status='unavailable', fetched_at=STAMP)


def get_price_info(attraction_id: str) -> list[PriceItem]:
    for attraction in search_attractions([], 20):
        if attraction.id == attraction_id:
            return [attraction.admission]
    raise ToolError('ATTRACTION_NOT_FOUND', '測試景點不存在')


class MockTools:
    """Optional failure injection for later agent integration tests."""
    def __init__(self, fail_on=()):
        self.fail_on = set(fail_on)

    def _check(self, name):
        if name in self.fail_on:
            raise ToolError('API_ERROR', f'模擬工具失敗：{name}')

    def search_attractions(self, preferences, limit):
        self._check('search_attractions')
        return search_attractions(preferences, limit)

    def get_weather(self, date, location):
        self._check('get_weather')
        return get_weather(date, location)

    def get_price_info(self, attraction_id):
        self._check('get_price_info')
        return get_price_info(attraction_id)
