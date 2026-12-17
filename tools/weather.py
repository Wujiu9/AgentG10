"""Taipei weather tool backed by Open-Meteo Forecast API."""
from __future__ import annotations

import datetime as dt
import json
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from core.contracts import WeatherInfo

TAIPEI_TZ = dt.timezone(dt.timedelta(hours=8))
OPEN_METEO_BASE_URL = "https://api.open-meteo.com/v1/forecast"
TAIPEI_LAT = 25.0330
TAIPEI_LON = 121.5654

WMO_CODE_MAP: dict[int, str] = {
    0: "晴朗",
    1: "大致晴朗",
    2: "多雲時晴",
    3: "陰天",
    45: "有霧",
    48: "濃霧",
    51: "毛毛雨",
    53: "小雨",
    55: "細雨",
    56: "凍毛毛雨",
    57: "凍雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    66: "凍雨",
    67: "強凍雨",
    80: "短暫陣雨",
    81: "陣雨",
    82: "大陣雨",
    95: "雷雨",
    96: "雷雨伴隨冰雹",
    99: "強雷雨伴隨冰雹",
}


def _now_taipei() -> dt.datetime:
    return dt.datetime.now(TAIPEI_TZ).replace(microsecond=0)


def _is_taipei_location(location: str) -> bool:
    loc = (location or "").strip().lower()
    return any(k in loc for k in ("臺北", "台北", "taipei"))


def build_scenario_weather(target_date: dt.date, condition: str = "rain") -> WeatherInfo:
    """建立模擬情境天氣，明確標註 status='scenario' 且不填降雨機率。"""
    cond_label = "模擬雨天" if condition == "rain" else condition
    return WeatherInfo(
        date=target_date,
        condition=cond_label,
        precipitation_probability=None,
        status="scenario",
        source_url=None,
        fetched_at=None,
    )


def get_weather(
    date: dt.date,
    location: str = "臺北市",
    *,
    timeout: int = 8,
) -> WeatherInfo:
    """查詢指定日期之臺北市天氣預報；超出預報範圍或連線失敗時回傳 unavailable。"""
    if not _is_taipei_location(location):
        return WeatherInfo(
            date=date,
            condition=None,
            precipitation_probability=None,
            status="unavailable",
            source_url=None,
            fetched_at=_now_taipei(),
        )

    params = urlencode({
        "latitude": TAIPEI_LAT,
        "longitude": TAIPEI_LON,
        "daily": "weather_code,precipitation_probability_max",
        "timezone": "Asia/Taipei",
        "forecast_days": 16,
    })
    url = f"{OPEN_METEO_BASE_URL}?{params}"
    fetched_at = _now_taipei()

    req = Request(url, headers={"User-Agent": "AgentG10-TaipeiTravelPlanner/1.0"})
    try:
        with urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return WeatherInfo(
                    date=date,
                    condition=None,
                    precipitation_probability=None,
                    status="unavailable",
                    source_url=url,
                    fetched_at=fetched_at,
                )
            payload = json.loads(resp.read().decode("utf-8"))
    except (URLError, TimeoutError, json.JSONDecodeError, OSError):
        return WeatherInfo(
            date=date,
            condition=None,
            precipitation_probability=None,
            status="unavailable",
            source_url=url,
            fetched_at=fetched_at,
        )

    daily = payload.get("daily") or {}
    dates = daily.get("time") or []
    codes = daily.get("weather_code") or []
    precip_probs = daily.get("precipitation_probability_max") or []

    target_str = date.isoformat()
    if target_str not in dates:
        return WeatherInfo(
            date=date,
            condition=None,
            precipitation_probability=None,
            status="unavailable",
            source_url=url,
            fetched_at=fetched_at,
        )

    idx = dates.index(target_str)
    raw_code = codes[idx] if idx < len(codes) else None
    raw_prob = precip_probs[idx] if idx < len(precip_probs) else None

    condition = WMO_CODE_MAP.get(int(raw_code), f"天氣代碼 {raw_code}") if raw_code is not None else "資料不足"
    prob: float | None = None
    if raw_prob is not None:
        val = float(raw_prob)
        if 0.0 <= val <= 100.0:
            prob = val

    return WeatherInfo(
        date=date,
        condition=condition,
        precipitation_probability=prob,
        status="forecast",
        source_url=url,
        fetched_at=fetched_at,
    )
