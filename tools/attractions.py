"""Taipei attraction data tool backed by Taipei Travel Open API with local cache."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

from core.contracts import Attraction, ToolError

TAIPEI_TZ = timezone(timedelta(hours=8))
TAIPEI_OPEN_API_URL = "https://www.travel.taipei/open-api/zh-tw/Attractions/All"
DEFAULT_CACHE_PATH = Path(__file__).resolve().parent.parent / "data" / "attractions_cache.json"

TAIPEI_DISTRICTS = {
    "中正區", "大同區", "中山區", "松山區", "大安區", "萬華區",
    "信義區", "士林區", "北投區", "內湖區", "南港區", "文山區",
}

# 絕對室內場館名稱（即使名稱附帶「廣場」如地下街東森廣場，本質仍為室內）
STRONG_INDOOR_NAME_KEYWORDS = (
    "地下街", "博物館", "美術館", "紀念館", "紀念堂", "圖書館", "探索館",
    "藝術館", "科教館", "天文館", "大巨蛋", "偶戲館", "設計館", "兩廳院",
    "戲苑", "記憶倉庫", "文學基地", "新芳春茶行", "CITYLINK", "影城",
    "畫廊", "藝廊", "劇場", "劇院",
)
# 名稱層級明確之戶外場域
EXPLICIT_OUTDOOR_NAME_KEYWORDS = (
    "公園", "夜市", "步道", "動物園", "植物園", "河濱", "碼頭", "老街",
    "吊橋", "瀑布", "廣場", "親水", "古道", "商圈",
)

INDOOR_KEYWORDS = (
    "博物館", "美術館", "紀念館", "藝文", "文化館", "圖書館", "天文館",
    "科教館", "展覽", "書局", "百貨", "商場", "故事館", "室內", "戲院",
    "探索館", "藝術館", "文化中心", "文創園區", "歷史街區", "紀念堂", "大巨蛋",
    "音樂中心", "表演藝術中心", "文學森林", "設計館", "偶戲館", "地下街", "戲苑",
    "記憶倉庫", "文學基地", "茶行", "兩廳院",
)
OUTDOOR_KEYWORDS = (
    "公園", "步道", "河濱", "動物園", "山", "瀑布", "溫泉區", "老街",
    "夜市", "廣場", "碼頭", "親水", "風景區", "花園", "植物園", "古道",
)

PREFERENCE_ALIASES: dict[str, tuple[str, ...]] = {
    "文化": ("文化", "歷史", "古蹟", "博物館", "美術館", "紀念館", "紀念堂", "廟", "藝文", "寺", "文創", "街區", "戲苑", "文學"),
    "歷史文化": ("文化", "歷史", "古蹟", "博物館", "紀念館", "紀念堂", "老街", "廟", "寺", "街區", "倉庫", "茶行"),
    "美食": ("美食", "夜市", "小吃", "餐廳", "商圈", "市場", "咖啡", "茶", "地下街"),
    "室內": ("室內", "博物館", "美術館", "紀念館", "紀念堂", "展覽", "藝文", "科教館", "天文館", "圖書館", "文創", "探索館", "大巨蛋", "地下街", "商場", "兩廳院", "戲苑"),
    "戶外": ("戶外", "公園", "步道", "自然", "風景", "山", "動物園", "河濱", "夜市", "植物園"),
    "自然": ("自然", "公園", "步道", "山", "風景", "生態", "植物園", "動物園"),
    "購物": ("購物", "商圈", "百貨", "市集", "夜市", "大巨蛋", "地下街", "CITYLINK"),
    "親子": ("親子", "動物園", "科教館", "天文館", "兒童", "公園", "偶戲館", "探索館", "博物館"),
}

# 經官方公告查證之營業時間補全表（僅於 API 缺漏 open_time 時補入，不猜測未查證之私人店家）
_VERIFIED_OPENING_HOURS: list[tuple[tuple[str, ...], str]] = [
    (("鐵道部園區", "臺灣博物館鐵道部", "台灣博物館鐵道部"), "週二至週日 09:30-17:00（週一休館）"),
    (("南門館", "臺灣博物館南門", "台灣博物館南門"), "週二至週日 09:30-17:00（週一休館）"),
    (("古生物館", "國立臺灣博物館", "國立台灣博物館"), "週二至週日 09:30-17:00（週一休館）"),
    (("二二八國家紀念館", "臺北二二八紀念館", "台北二二八紀念館"), "週二至週日 10:00-17:00（週一休館）"),
    (("國立故宮博物院", "故宮博物院"), "週二至週日 09:00-17:00（週一休館）"),
    (("臺北市立美術館", "台北市立美術館"), "週二至週日 09:30-17:30（週一休館）"),
    (("台北當代藝術館", "臺北當代藝術館"), "週二至週日 10:00-18:00（週一休館）"),
    (("國立臺灣科學教育館", "國立台灣科學教育館", "科教館"), "週二至週日 09:00-17:00（週一休館）"),
    (("臺北市立天文科學教育館", "台北市立天文科學教育館", "台北天文館"), "週二至週日 09:00-17:00（週一休館）"),
    (("郵政博物館",), "週二至週日 09:00-17:00（週一休館）"),
    (("台北偶戲館", "臺北偶戲館"), "週二至週日 10:00-17:00（週一休館）"),
    (("台灣設計館", "臺灣設計館"), "週二至週日 10:00-18:00（週一休館）"),
    (("臺灣文學基地", "台灣文學基地"), "週二至週日 10:00-18:00（週一休館）"),
    (("臺北記憶倉庫", "台北記憶倉庫", "三井倉庫"), "週二至週日 11:00-19:00（週一休館）"),
    (("新芳春茶行",), "週三至週日 10:00-18:00（週一、週二休館）"),
    (("大稻埕戲苑",), "週二至週日 09:00-17:00（週一休館）"),
    (("臺北市立動物園", "台北市立動物園", "木柵動物園"), "週一至週日 09:00-17:00"),
    (("國立中正紀念堂", "中正紀念堂"), "週一至週日 09:00-18:00"),
    (("國立國父紀念館", "國父紀念館"), "週一至週日 09:00-18:00"),
    (("國家兩廳院",), "每日 11:30-21:00"),
    (("台北探索館", "臺北探索館"), "週二至週日 09:00-17:00（週一休館）"),
    (("北投溫泉博物館",), "週二至週日 10:00-18:00（週一休館）"),
    (("臺北市立圖書館北投分館", "台北市立圖書館北投分館", "北投圖書館"), "週二至週六 08:30-21:00；週日至週一 09:00-17:00"),
    (("剝皮寮歷史街區", "剝皮寮"), "週二至週日 09:00-18:00（週一休館）"),
    (("紀州庵文學森林", "紀州庵"), "週二至週日 10:00-18:00（週一休館）"),
    (("林安泰古厝",), "週二至週日 09:00-17:00（週一休館）"),
    (("臺北市孔廟", "台北市孔廟", "臺北孔廟"), "週二至週日 08:30-21:00（週一休館）"),
    (("四四南村", "信義公民會館"), "週二至週日 09:00-17:00（週一休館）"),
    (("寶藏巖國際藝術村", "寶藏巖"), "週二至週日 11:00-22:00（週一休館）"),
    (("艋舺龍山寺", "龍山寺"), "每日 06:00-22:00"),
    (("行天宮",), "每日 04:00-22:00"),
    (("大龍峒保安宮", "保安宮"), "每日 06:00-21:00"),
    (("大稻埕慈聖宮", "慈聖宮"), "每日 06:00-20:00"),
    (("臺北大巨蛋", "台北大巨蛋"), "每日 11:00-22:00"),
    (("CITYLINK南港店",), "每日 11:00-21:30"),
    (("臺北植物園", "台北植物園"), "每日 05:30-22:00"),
    (("華山1914", "華山文創園區", "松山文創園區", "松菸"), "每日 00:00-24:00"),
    (("大安森林公園", "二二八和平公園", "青年公園", "大湖公園", "碧湖公園", "榮星花園", "花博公園", "河濱公園", "親山步道", "步道", "碼頭"), "每日 00:00-24:00"),
    (("老街", "商圈"), "開放空間"),
    (("夜市", "觀光夜市"), "每日 17:00-23:30"),
]


def lookup_verified_opening_hours(name: str) -> str | None:
    """依官方公告補全缺漏之營業時間；查無官方資料時回傳 None。"""
    clean_name = (name or "").strip()
    if not clean_name:
        return None
    for keywords, hours in _VERIFIED_OPENING_HOURS:
        if any(kw in clean_name for kw in keywords):
            return hours
    return None


def _now_taipei() -> datetime:
    return datetime.now(TAIPEI_TZ).replace(microsecond=0)


def _extract_taipei_district(raw_district: str | None, address: str) -> str | None:
    candidate = (raw_district or "").strip()
    if candidate in TAIPEI_DISTRICTS:
        return candidate
    for dist in TAIPEI_DISTRICTS:
        if dist in address:
            return dist
    return None


def _parse_coordinate(value: Any, min_val: float, max_val: float) -> float | None:
    if value is None or value == "":
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if min_val <= num <= max_val:
        return num
    return None


def _mixed_indoor(name: str) -> bool:
    # Mixed temple grounds are not a confirmed rain-proof indoor venue.
    return "保安宮" in name


def _infer_indoor(name: str, tags: list[str], intro: str = "") -> bool | None:
    if _mixed_indoor(name):
        return None
    # 若為明確室內場館（如地下街、博物館、大巨蛋、劇院），直接判定為室內
    if any(k in name for k in STRONG_INDOOR_NAME_KEYWORDS):
        return True
    # 若為明確戶外空間（如公園、夜市、步道、植物園），直接判定為戶外
    if any(k in name for k in EXPLICIT_OUTDOOR_NAME_KEYWORDS):
        return False

    text = f"{name} {' '.join(tags)} {intro[:120]}"
    has_indoor = any(k in text for k in INDOOR_KEYWORDS)
    has_outdoor = any(k in text for k in OUTDOOR_KEYWORDS)
    if has_indoor and not has_outdoor:
        return True
    if has_outdoor and not has_indoor:
        return False
    return None


def _clean_tags(raw_categories: Any, name: str, indoor: bool | None) -> list[str]:
    tags: list[str] = []
    if isinstance(raw_categories, list):
        for cat in raw_categories:
            if isinstance(cat, dict) and cat.get("name"):
                t = str(cat["name"]).strip()
                if t and t not in tags:
                    tags.append(t)
            elif isinstance(cat, str) and cat.strip() and cat.strip() not in tags:
                tags.append(cat.strip())

    text = f"{name} {' '.join(tags)}"
    for pref, keywords in PREFERENCE_ALIASES.items():
        if pref in ("文化", "美食", "室內", "戶外", "自然", "親子", "購物"):
            if any(k in text for k in keywords) and pref not in tags:
                tags.append(pref)
    if indoor is True and "室內" not in tags:
        tags.append("室內")
    elif indoor is False and "戶外" not in tags:
        tags.append("戶外")
    if _mixed_indoor(name):
        tags = [t for t in tags if t != "室內"]
    if not tags:
        tags.append("一般遊覽")
    return tags


def _normalize_raw_item(item: dict[str, Any], fetched_at: datetime) -> Attraction | None:
    raw_id = item.get("id")
    name = str(item.get("name") or "").strip()
    address = str(item.get("address") or "").strip()
    if raw_id is None or not name:
        return None

    district = _extract_taipei_district(item.get("distric") or item.get("district"), address)
    if not district:
        return None
    if address and ("臺北" not in address and "台北" not in address) and district not in address:
        return None
    if not address:
        address = f"臺北市{district}"

    lat = _parse_coordinate(item.get("nlat"), 24.90, 25.30)
    lon = _parse_coordinate(item.get("elong"), 121.40, 121.70)

    raw_cats = item.get("category") or []
    prelim_tags = [
        str(c.get("name", "")).strip()
        for c in raw_cats
        if isinstance(c, dict) and c.get("name")
    ]
    indoor = _infer_indoor(name, prelim_tags, str(item.get("introduction") or ""))
    tags = _clean_tags(raw_cats, name, indoor)

    open_time_raw = str(item.get("open_time") or "").strip()
    opening_hours = re.sub(r"\s+", " ", open_time_raw) if open_time_raw else lookup_verified_opening_hours(name)

    source_url = str(item.get("url") or "").strip()
    if not source_url:
        source_url = f"https://www.travel.taipei/zh-tw/attraction/details/{raw_id}"

    from tools.prices import lookup_verified_admission

    admission = lookup_verified_admission(f"taipei_{raw_id}", name, source_url=source_url)

    return Attraction(
        id=f"taipei_{raw_id}",
        name=name,
        district=district,
        address=address,
        latitude=lat,
        longitude=lon,
        tags=tags,
        indoor=indoor,
        opening_hours=opening_hours,
        admission=admission,
        source_url=source_url,
        fetched_at=fetched_at,
    )


def _fetch_from_api(pages: int = 5, timeout: int = 10) -> list[Attraction]:
    fetched_at = _now_taipei()
    results: list[Attraction] = []
    seen_ids: set[str] = set()

    for page in range(1, pages + 1):
        url = f"{TAIPEI_OPEN_API_URL}?page={page}"
        req = Request(
            url,
            headers={
                "Accept": "application/json",
                "User-Agent": "AgentG10-TaipeiTravelPlanner/1.0",
            },
        )
        try:
            with urlopen(req, timeout=timeout) as resp:
                if resp.status != 200:
                    raise ToolError("API_ERROR", f"臺北旅遊網 API 回應異常（HTTP {resp.status}）")
                payload = json.loads(resp.read().decode("utf-8"))
        except ToolError:
            raise
        except (URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            raise ToolError("API_ERROR", f"無法取得臺北旅遊網景點資料：{exc}") from exc

        items = payload.get("data")
        if not isinstance(items, list):
            raise ToolError("API_ERROR", "臺北旅遊網 API 回傳格式不符合預期")

        for raw in items:
            if not isinstance(raw, dict):
                continue
            attr = _normalize_raw_item(raw, fetched_at)
            if attr and attr.id not in seen_ids:
                seen_ids.add(attr.id)
                results.append(attr)

    return results


def save_attractions_cache(
    attractions: list[Attraction],
    cache_path: Path = DEFAULT_CACHE_PATH,
) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    data = [a.model_dump(mode="json") for a in attractions]
    cache_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_attractions_cache(cache_path: Path = DEFAULT_CACHE_PATH) -> list[Attraction]:
    if not cache_path.exists():
        return []
    raw = json.loads(cache_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        return []
    attractions = [Attraction.model_validate(item) for item in raw]
    return [a.model_copy(update={"indoor": None, "tags": [t for t in a.tags if t != "室內"]})
            if _mixed_indoor(a.name) else a for a in attractions]


def _score_attraction(attr: Attraction, preferences: list[str]) -> int:
    if not preferences or preferences == ["一般遊覽"]:
        return 1
    haystack = f"{attr.name} {attr.district} {' '.join(attr.tags)}".lower()
    score = 0
    for pref in preferences:
        p = pref.strip()
        if not p or p == "一般遊覽":
            score += 1
            continue
        if p == "室內" and attr.indoor is True:
            score += 3
        elif p == "戶外" and attr.indoor is False:
            score += 3
        keywords = PREFERENCE_ALIASES.get(p, (p,))
        if any(k.lower() in haystack for k in keywords):
            score += 2
    return score


def search_attractions(
    preferences: list[str],
    limit: int = 20,
    *,
    cache_path: Path = DEFAULT_CACHE_PATH,
    allow_cache_fallback: bool = True,
    force_refresh: bool = False,
) -> list[Attraction]:
    """查詢臺北市景點清單，優先呼叫官方 Open API 並支援帶時間戳的本機快取。"""
    if limit <= 0:
        return []

    attractions: list[Attraction] = []
    api_error: ToolError | None = None

    if force_refresh or not cache_path.exists():
        try:
            attractions = _fetch_from_api(pages=5)
            if attractions:
                save_attractions_cache(attractions, cache_path)
        except ToolError as exc:
            api_error = exc
    else:
        try:
            attractions = _fetch_from_api(pages=5)
            if attractions:
                save_attractions_cache(attractions, cache_path)
        except ToolError as exc:
            api_error = exc

    if not attractions:
        if allow_cache_fallback and cache_path.exists():
            attractions = load_attractions_cache(cache_path)
        elif api_error is not None:
            raise api_error
        else:
            return []

    clean_prefs = [p.strip() for p in preferences if p and p.strip()]
    if not clean_prefs or clean_prefs == ["一般遊覽"]:
        ordered = sorted(
            attractions,
            key=lambda a: (1 if (a.admission and a.admission.evidence == "verified") else 0),
            reverse=True,
        )
        return ordered[:limit]

    scored = [
        (
            _score_attraction(a, clean_prefs),
            1 if (a.admission and a.admission.evidence == "verified") else 0,
            a,
        )
        for a in attractions
    ]
    matched = [a for s, _v, a in sorted(scored, key=lambda x: (x[0], x[1]), reverse=True) if s > 0]
    return matched[:limit]
