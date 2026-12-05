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

INDOOR_KEYWORDS = (
    "博物館", "美術館", "紀念館", "藝文", "文化館", "圖書館", "天文館",
    "科教館", "展覽", "書局", "百貨", "商場", "故事館", "室內", "戲院",
    "探索館", "藝術館", "文化中心", "文創園區", "歷史街區", "紀念堂", "大巨蛋",
    "音樂中心", "表演藝術中心", "文學森林", "設計館", "偶戲館",
)
OUTDOOR_KEYWORDS = (
    "公園", "步道", "河濱", "動物園", "山", "瀑布", "溫泉區", "老街",
    "夜市", "廣場", "碼頭", "親水", "風景區", "花園", "植物園", "古道",
)

PREFERENCE_ALIASES: dict[str, tuple[str, ...]] = {
    "文化": ("文化", "歷史", "古蹟", "博物館", "美術館", "紀念館", "紀念堂", "廟", "藝文", "寺", "文創", "街區"),
    "歷史文化": ("文化", "歷史", "古蹟", "博物館", "紀念館", "紀念堂", "老街", "廟", "寺", "街區"),
    "美食": ("美食", "夜市", "小吃", "餐廳", "商圈", "市場", "咖啡", "茶"),
    "室內": ("室內", "博物館", "美術館", "紀念館", "紀念堂", "展覽", "藝文", "科教館", "天文館", "圖書館", "文創", "探索館"),
    "戶外": ("戶外", "公園", "步道", "自然", "風景", "山", "動物園", "河濱", "夜市"),
    "自然": ("自然", "公園", "步道", "山", "風景", "生態", "植物園", "動物園"),
    "購物": ("購物", "商圈", "百貨", "市集", "夜市", "大巨蛋"),
    "親子": ("親子", "動物園", "科教館", "天文館", "兒童", "公園", "偶戲館", "探索館"),
}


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


def _infer_indoor(name: str, tags: list[str], intro: str = "") -> bool | None:
    text = f"{name} {' '.join(tags)} {intro[:120]}"
    has_indoor = any(k in text for k in INDOOR_KEYWORDS)
    has_outdoor = any(k in text for k in OUTDOOR_KEYWORDS)
    if has_indoor and not has_outdoor:
        return True
    if has_outdoor and not has_indoor:
        return False
    # 若名稱本身明確屬於室內館舍，優先判定為室內
    if any(k in name for k in ("博物館", "美術館", "紀念館", "紀念堂", "圖書館", "探索館", "藝術館", "科教館", "天文館")):
        return True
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
    opening_hours = re.sub(r"\s+", " ", open_time_raw) if open_time_raw else None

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
    return [Attraction.model_validate(item) for item in raw]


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

    # 優先排序具有已查證票價的候選景點，方便 AI 規劃出價格明確的方案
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
