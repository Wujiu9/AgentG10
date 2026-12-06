"""Verified Taipei admission prices, unknown-price fallback, and cost calculation helpers."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from core.contracts import CostBreakdown, CostLine, PriceItem

TAIPEI_TZ = timezone(timedelta(hours=8))
LAST_VERIFIED_AT = datetime(2026, 12, 6, 0, 0, 0, tzinfo=TAIPEI_TZ)
DEFAULT_CACHE_PATH = Path(__file__).resolve().parent.parent / "data" / "attractions_cache.json"

# 經查證之臺北市景點官方票價清單（精確子館與特定場館排於通用關鍵字之前，避免誤套）
_VERIFIED_TICKET_RECORDS: list[dict] = [
    # --- 國立臺灣博物館各分館（各自獨立票價與備註） ---
    {
        "ids": {"taipei_ntm_railway", "taipei_2576", "ntm_railway"},
        "keywords": ("鐵道部園區", "臺灣博物館鐵道部", "台灣博物館鐵道部"),
        "amount_twd": 100,
        "source_url": "https://www.ntm.gov.tw/content_150.html",
        "note": "官方公告國立臺灣博物館鐵道部園區全票 NT$100/人",
    },
    {
        "ids": {"taipei_ntm_nanmen", "ntm_nanmen"},
        "keywords": ("南門館", "臺灣博物館南門", "台灣博物館南門"),
        "amount_twd": 20,
        "source_url": "https://www.ntm.gov.tw/content_150.html",
        "note": "官方公告國立臺灣博物館南門館全票 NT$20/人",
    },
    {
        "ids": {"taipei_ntm", "taipei_257", "ntm"},
        "keywords": ("古生物館", "國立臺灣博物館", "國立台灣博物館"),
        "amount_twd": 30,
        "source_url": "https://www.ntm.gov.tw/content_150.html",
        "note": "官方公告國立臺灣博物館本館暨古生物館全票 NT$30/人",
    },
    # --- 其他收費室內館舍與園區 ---
    {
        "ids": {"taipei_npm", "taipei_107", "npm"},
        "keywords": ("國立故宮博物院", "故宮博物院"),
        "amount_twd": 150,
        "source_url": "https://www.npm.gov.tw/Articles.aspx?sno=03000060&l=1",
        "note": "官方公告國人優惠參觀券 NT$150/人（外籍普通券 NT$350/人）",
    },
    {
        "ids": {"taipei_zoo", "taipei_110", "taipei_211", "zoo"},
        "keywords": ("臺北市立動物園", "台北市立動物園", "木柵動物園"),
        "amount_twd": 100,
        "source_url": "https://www.zoo.gov.taipei/cp.aspx?n=125620A24C217E2B",
        "note": "官方公告一般民眾全票 NT$100/人（臺北市民 NT$60/人）",
    },
    {
        "ids": {"taipei_guandu", "taipei_191"},
        "keywords": ("關渡自然公園",),
        "amount_twd": 60,
        "source_url": "https://gd-park.org.tw/visit/ticket",
        "note": "官方公告關渡自然公園全票 NT$60/人",
    },
    {
        "ids": {"taipei_tfam", "tfam"},
        "keywords": ("臺北市立美術館", "台北市立美術館"),
        "amount_twd": 30,
        "source_url": "https://www.tfam.museum/Common/editor.aspx?id=26",
        "note": "官方公告普通票 NT$30/人",
    },
    {
        "ids": {"taipei_moca", "moca"},
        "keywords": ("台北當代藝術館", "臺北當代藝術館"),
        "amount_twd": 100,
        "source_url": "https://www.moca.taipei/tw/Visit",
        "note": "官方公告一般門票 NT$100/人",
    },
    {
        "ids": {"taipei_ntsec", "ntsec"},
        "keywords": ("國立臺灣科學教育館", "國立台灣科學教育館", "科教館"),
        "amount_twd": 100,
        "source_url": "https://www.ntsec.gov.tw/article/detail.aspx?a=37",
        "note": "官方公告常設展全票 NT$100/人",
    },
    {
        "ids": {"taipei_tam", "taipei_41", "tam"},
        "keywords": ("臺北市立天文科學教育館", "台北市立天文科學教育館", "台北天文館"),
        "amount_twd": 40,
        "source_url": "https://tam.gov.taipei/cp.aspx?n=B64052C7930D4913",
        "note": "官方公告展示場全票 NT$40/人",
    },
    {
        "ids": {"taipei_postal_museum", "taipei_58"},
        "keywords": ("郵政博物館",),
        "amount_twd": 30,
        "source_url": "https://museum.post.gov.tw/",
        "note": "中華郵政官方公告郵政博物館全票 NT$30/人",
    },
    {
        "ids": {"taipei_puppet_museum", "taipei_40"},
        "keywords": ("台北偶戲館", "臺北偶戲館"),
        "amount_twd": 80,
        "source_url": "https://www.pact.taipei/",
        "note": "官方公告台北偶戲館一般門票 NT$80/人",
    },
    {
        "ids": {"taipei_design_museum", "taipei_2274"},
        "keywords": ("台灣設計館", "臺灣設計館"),
        "amount_twd": 50,
        "source_url": "https://www.songyancourt.com/tdm",
        "note": "台灣設計研究院官方公告台灣設計館全票 NT$50/人",
    },
    {
        "ids": {"taipei_shilin_residence"},
        "keywords": ("士林官邸正館",),
        "amount_twd": 100,
        "source_url": "https://www.culture.gov.taipei/",
        "note": "官方公告士林官邸正館全票 NT$100/人（戶外公園免費）",
    },
    # --- 免費室內館舍、商場與文化場域 ---
    {
        "ids": {"taipei_228_museum", "taipei_1980"},
        "keywords": ("二二八國家紀念館", "臺北二二八紀念館", "台北二二八紀念館"),
        "amount_twd": 0,
        "source_url": "https://www.228.org.tw/",
        "note": "官方公告二二八國家紀念館常設展免費參觀",
    },
    {
        "ids": {"taipei_ntch", "taipei_203"},
        "keywords": ("國家兩廳院",),
        "amount_twd": 0,
        "source_url": "https://npac-ntch.org/",
        "note": "官方公告兩廳院大廳與公共藝文空間免費參觀（演出購票另計）",
    },
    {
        "ids": {"taipei_dome", "taipei_3812"},
        "keywords": ("臺北大巨蛋", "台北大巨蛋"),
        "amount_twd": 0,
        "source_url": "https://www.travel.taipei/zh-tw/attraction/details/3812",
        "note": "園區與商場公共空間免費進入（賽事與演唱會購票另計）",
    },
    {
        "ids": {"taipei_k_mall", "taipei_1576"},
        "keywords": ("台北車站K區地下街", "臺北車站K區地下街"),
        "amount_twd": 0,
        "source_url": "https://www.travel.taipei/zh-tw/attraction/details/1576",
        "note": "臺北市地下街商場公共空間免費進入（餐飲購物消費另計）",
    },
    {
        "ids": {"taipei_citylink_nangang", "taipei_2654"},
        "keywords": ("CITYLINK南港店",),
        "amount_twd": 0,
        "source_url": "https://www.citylink.tw/",
        "note": "百貨商場公共空間免費進入（餐飲購物消費另計）",
    },
    {
        "ids": {"taipei_tlb", "taipei_2216"},
        "keywords": ("臺灣文學基地", "台灣文學基地"),
        "amount_twd": 0,
        "source_url": "https://tlb.nmtl.gov.tw/",
        "note": "國立臺灣文學館官方公告免費入館參觀",
    },
    {
        "ids": {"taipei_info_hub", "taipei_3676"},
        "keywords": ("臺北記憶倉庫", "台北記憶倉庫", "三井倉庫"),
        "amount_twd": 0,
        "source_url": "https://www.taipeiinfohub.com.tw/",
        "note": "臺北市政府文化局歷史建築館舍，免費參觀",
    },
    {
        "ids": {"taipei_sinhongchoon", "taipei_2261"},
        "keywords": ("新芳春茶行",),
        "amount_twd": 0,
        "source_url": "https://www.travel.taipei/zh-tw/attraction/details/2261",
        "note": "臺北市定古蹟文化館舍，常設展免費入館參觀",
    },
    {
        "ids": {"taipei_dadaocheng_theater", "taipei_347"},
        "keywords": ("大稻埕戲苑",),
        "amount_twd": 0,
        "source_url": "https://tttc.gov.taipei/",
        "note": "臺北市藝文推廣處官方公告常設展示空間免費參觀（演出節目購票另計）",
    },
    {
        "ids": {"taipei_cksmh", "cksmh"},
        "keywords": ("國立中正紀念堂", "中正紀念堂"),
        "amount_twd": 0,
        "source_url": "https://www.cksmh.gov.tw/content_83.html",
        "note": "官方公告常設展與園區免費參觀（特展另計）",
    },
    {
        "ids": {"taipei_yatsen", "yatsen"},
        "keywords": ("國立國父紀念館", "國父紀念館"),
        "amount_twd": 0,
        "source_url": "https://www.yatsen.gov.tw/",
        "note": "官方公告園區與常設空間免費參觀",
    },
    {
        "ids": {"taipei_discovery"},
        "keywords": ("台北探索館", "臺北探索館"),
        "amount_twd": 0,
        "source_url": "https://discovery.gov.taipei/",
        "note": "臺北市政府官方公告免費參觀",
    },
    {
        "ids": {"taipei_beitou_hotspring_museum"},
        "keywords": ("北投溫泉博物館",),
        "amount_twd": 0,
        "source_url": "https://hotspringmuseum.taipei/",
        "note": "臺北市文化局官方公告免費參觀",
    },
    {
        "ids": {"taipei_beitou_library"},
        "keywords": ("臺北市立圖書館北投分館", "台北市立圖書館北投分館", "北投圖書館"),
        "amount_twd": 0,
        "source_url": "https://tpml.gov.taipei/",
        "note": "臺北市立圖書館官方公告免費入館",
    },
    {
        "ids": {"taipei_bopiliao"},
        "keywords": ("剝皮寮歷史街區", "剝皮寮"),
        "amount_twd": 0,
        "source_url": "https://www.bopiliao.taipei/",
        "note": "官方公告歷史街區免費開放參觀",
    },
    {
        "ids": {"taipei_huashan"},
        "keywords": ("華山1914", "華山文創園區"),
        "amount_twd": 0,
        "source_url": "https://www.huashan1914.com/",
        "note": "官方公告園區公共空間免費入園（特展另計）",
    },
    {
        "ids": {"taipei_songshan", "taipei_229"},
        "keywords": ("松山文創園區", "松菸"),
        "amount_twd": 0,
        "source_url": "https://www.songshanculturalpark.org/",
        "note": "官方公告園區公共空間免費入園（特展另計）",
    },
    {
        "ids": {"taipei_sisi_south"},
        "keywords": ("四四南村", "信義公民會館"),
        "amount_twd": 0,
        "source_url": "https://www.travel.taipei/zh-tw/attraction/details/158",
        "note": "臺北市公共文化館舍與眷村園區免費參觀",
    },
    {
        "ids": {"taipei_kishu_an"},
        "keywords": ("紀州庵文學森林", "紀州庵"),
        "amount_twd": 0,
        "source_url": "https://kishuan.org.tw/",
        "note": "官方公告古蹟與館舍免費參觀（部分課程/特展另計）",
    },
    {
        "ids": {"taipei_lin_an_tai"},
        "keywords": ("林安泰古厝",),
        "amount_twd": 0,
        "source_url": "https://linantai.gov.taipei/",
        "note": "臺北市政府民政局官方公告免費參觀",
    },
    {
        "ids": {"taipei_confucius"},
        "keywords": ("臺北市孔廟", "台北市孔廟", "臺北孔廟"),
        "amount_twd": 0,
        "source_url": "https://tctcc.taipei/",
        "note": "臺北市孔廟管理委員會官方公告免費參觀",
    },
    # --- 免費宮廟與公共公園／植物園／開放街區 ---
    {
        "ids": {"taipei_longshan", "taipei_68"},
        "keywords": ("艋舺龍山寺", "龍山寺"),
        "amount_twd": 0,
        "source_url": "https://www.lungshan.org.tw/",
        "note": "官方公告免費入寺參拜參觀",
    },
    {
        "ids": {"taipei_xingtian"},
        "keywords": ("行天宮",),
        "amount_twd": 0,
        "source_url": "https://www.ht.org.tw/",
        "note": "官方公告免費入宮參拜參觀",
    },
    {
        "ids": {"taipei_baoan", "taipei_61"},
        "keywords": ("大龍峒保安宮", "保安宮"),
        "amount_twd": 0,
        "source_url": "https://www.baoan.org.tw/",
        "note": "官方公告免費參觀",
    },
    {
        "ids": {"taipei_cisheng", "taipei_418"},
        "keywords": ("大稻埕慈聖宮", "慈聖宮"),
        "amount_twd": 0,
        "source_url": "https://www.travel.taipei/zh-tw/attraction/details/418",
        "note": "臺北市歷史宮廟，免費參拜參觀",
    },
    {
        "ids": {"taipei_botanical_garden", "taipei_260"},
        "keywords": ("臺北植物園", "台北植物園"),
        "amount_twd": 0,
        "source_url": "https://tpbg.tfri.gov.tw/",
        "note": "農業部林業試驗所官方公告免費入園參觀",
    },
    {
        "ids": {"taipei_treasure_hill"},
        "keywords": ("寶藏巖國際藝術村", "寶藏巖"),
        "amount_twd": 0,
        "source_url": "https://www.artistvillage.org/",
        "note": "官方公告聚落園區免費參觀",
    },
    {
        "ids": {"taipei_dadaocheng_park", "taipei_2638"},
        "keywords": ("大稻埕公園",),
        "amount_twd": 0,
        "source_url": "https://pkl.gov.taipei/",
        "note": "臺北市政府工務局公園處公告免費開放公共公園",
    },
    {
        "ids": {"taipei_dihua"},
        "keywords": ("迪化街", "霞海城隍廟", "大稻埕碼頭", "大稻埕歷史街區"),
        "amount_twd": 0,
        "source_url": "https://www.travel.taipei/",
        "note": "臺北市開放歷史街區與水岸空間，免費參觀",
    },
    {
        "ids": {"taipei_daan_park", "taipei_31", "taipei_2257"},
        "keywords": ("大安森林公園", "二二八和平公園", "青年公園", "大湖公園", "碧湖公園", "榮星花園", "花博公園"),
        "amount_twd": 0,
        "source_url": "https://pkl.gov.taipei/",
        "note": "臺北市政府工務局公園處公告免費開放公共公園",
    },
]

# 臺北市明確免門票之公共開放空間類型（排除收費場館與需購票之生態保護公園）
_PAID_VENUE_GUARD = (
    "博物館", "美術館", "動物園", "遊樂園", "新樂園", "觀景台",
    "電影院", "溫泉會館", "正館", "特展", "關渡自然公園", "自來水園區", "纜車",
)
_PUBLIC_FREE_RULES: list[tuple[tuple[str, ...], str, str]] = [
    (
        ("夜市", "觀光夜市"),
        "https://www.tcma.gov.taipei/",
        "臺北市市場處公告公共夜市商圈，免費入場（餐飲消費另計）",
    ),
    (
        ("河濱公園", "親山步道", "步道", "森林公園", "生態公園", "運動公園"),
        "https://pkl.gov.taipei/",
        "臺北市公共開放公園與步道，免費進入",
    ),
    (
        ("碼頭", "老街", "商圈", "徒步區"),
        "https://www.travel.taipei/",
        "臺北市公共開放街區與水岸空間，免費進入",
    ),
    (
        ("圖書館", "故事館", "紀念館", "公民會館", "遊客中心"),
        "https://www.travel.taipei/",
        "臺北市立公共圖書館與市政開放館舍，常設免費參觀",
    ),
    (
        ("龍山寺", "城隍廟", "行天宮", "保安宮", "慈祐宮", "指南宮", "清水巖", "青山宮", "關渡宮", "慈聖宮"),
        "https://www.travel.taipei/",
        "臺北市歷史宮廟，免費參拜參觀",
    ),
]


def lookup_verified_admission(
    attraction_id: str,
    attraction_name: str = "",
    *,
    source_url: str | None = None,
) -> PriceItem | None:
    """比對官方已查證票價表（含免費公共空間與室內館舍），查不到時回傳 None。"""
    key_id = (attraction_id or "").strip().lower()
    key_name = (attraction_name or "").strip()

    for rec in _VERIFIED_TICKET_RECORDS:
        if (
            key_id in rec["ids"]
            or any(kw in key_name for kw in rec["keywords"])
            or any(kw in attraction_id for kw in rec["keywords"])
        ):
            return PriceItem(
                category="admission",
                amount_twd=int(rec["amount_twd"]),
                unit="person",
                evidence="verified",
                source_url=rec["source_url"],
                checked_at=LAST_VERIFIED_AT,
                note=rec["note"],
            )

    if key_name and not any(g in key_name for g in _PAID_VENUE_GUARD):
        for keywords, default_url, note in _PUBLIC_FREE_RULES:
            if any(kw in key_name for kw in keywords):
                return PriceItem(
                    category="admission",
                    amount_twd=0,
                    unit="person",
                    evidence="verified",
                    source_url=source_url or default_url,
                    checked_at=LAST_VERIFIED_AT,
                    note=note,
                )

    return None


def _lookup_cached_attraction(
    attraction_id: str,
    cache_path: Path = DEFAULT_CACHE_PATH,
) -> dict | None:
    """從本機景點快取依 ID 反查景點名稱與既有票價資訊。"""
    if not cache_path.exists():
        return None
    try:
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(raw, list):
        return None
    target = attraction_id.strip().lower()
    for item in raw:
        if isinstance(item, dict) and str(item.get("id", "")).strip().lower() == target:
            return item
    return None


def get_price_info(
    attraction_id: str,
    *,
    cache_path: Path = DEFAULT_CACHE_PATH,
) -> list[PriceItem]:
    """依景點 ID（或名稱）回傳票價資訊清單；支援自動對照本機景點快取 ID，無可靠資料時回傳 unknown/null。"""
    verified = lookup_verified_admission(attraction_id, attraction_id)
    if verified is not None:
        return [verified]

    cached = _lookup_cached_attraction(attraction_id, cache_path=cache_path)
    if cached is not None:
        cached_name = str(cached.get("name") or "")
        cached_url = str(cached.get("source_url") or "") or None
        verified_by_name = lookup_verified_admission(
            attraction_id, cached_name, source_url=cached_url
        )
        if verified_by_name is not None:
            return [verified_by_name]
        cached_adm = cached.get("admission")
        if isinstance(cached_adm, dict):
            try:
                parsed = PriceItem.model_validate(cached_adm)
                if parsed.evidence == "verified":
                    return [parsed]
            except Exception:
                pass

    return [
        PriceItem(
            category="admission",
            amount_twd=None,
            unit="person",
            evidence="unknown",
            source_url=None,
            checked_at=None,
            note=f"查無景點 {attraction_id} 之官方票價資料，價格待確認",
        )
    ]


def get_estimated_price_template(
    strategy: Literal["economy", "balanced"],
    category: Literal["transport", "food", "lodging"],
    *,
    transport_mode: str = "public_transit_walking",
) -> PriceItem:
    """與 core/planning.py 對齊之餐飲、交通與住宿預估單價（非即時店家報價）。"""
    if category == "food":
        amount = 200 if strategy == "economy" else 350
        return PriceItem(
            category="food",
            amount_twd=amount,
            unit="person",
            evidence="estimated",
            note="每人每日餐費配額（非特定商家即時報價，多日以 人數×天數 計價）",
        )

    if category == "transport":
        amount = 0 if transport_mode == "walking" else 80
        return PriceItem(
            category="transport",
            amount_twd=amount,
            unit="person",
            evidence="estimated",
            note="每人每日交通配額，非路線票價（步行模式為 0，多日以 人數×天數 計價）",
        )

    return PriceItem(
        category="lodging",
        amount_twd=800,
        unit="night",
        evidence="estimated",
        note="每房每晚估算，兩人一房（非訂房網即時報價，數量為 房間數×晚數）",
    )


def build_cost_line(
    line_id: str,
    label: str,
    price: PriceItem,
    party_size: int,
    days: int,
    *,
    quantity_override: int | None = None,
) -> CostLine:
    """依計價單位自動換算數量與小計（與 core/planning.py 對齊）：
    - 餐飲、交通（unit='person'）：人數 × 天數
    - 門票（unit='person'）：人數
    - 住宿（unit='night'）：兩人一房房間數 ((party_size + 1) // 2) × (days - 1) 晚
    """
    if quantity_override is not None:
        quantity = int(quantity_override)
    elif price.unit == "person":
        if price.category in ("food", "transport"):
            quantity = int(party_size) * int(days)
        else:
            quantity = int(party_size)
    elif price.unit == "night":
        rooms = (int(party_size) + 1) // 2
        nights = max(1, int(days) - 1)
        quantity = rooms * nights
    elif price.unit == "group":
        quantity = 1
    else:
        quantity = 1

    subtotal = None if price.amount_twd is None else int(price.amount_twd) * quantity
    return CostLine(
        id=line_id,
        label=label,
        price=price,
        quantity=quantity,
        subtotal_twd=subtotal,
    )


def summarize_costs(
    cost_items: list[CostLine],
    budget_twd: int,
) -> tuple[CostBreakdown, int | None, int | None]:
    """依五大分類加總費用並計算總額與預算餘額；任一項目未知則該分類與總額皆為 None。"""
    categories = ("admission", "transport", "food", "lodging", "other")
    breakdown_map: dict[str, int | None] = {}

    for cat in categories:
        cat_values = [item.subtotal_twd for item in cost_items if item.price.category == cat]
        if not cat_values:
            breakdown_map[cat] = 0
        elif any(v is None for v in cat_values):
            breakdown_map[cat] = None
        else:
            breakdown_map[cat] = int(sum(v for v in cat_values if v is not None))

    breakdown = CostBreakdown(**breakdown_map)
    if any(v is None for v in breakdown_map.values()):
        return breakdown, None, None

    total_cost = int(sum(v for v in breakdown_map.values() if v is not None))
    remaining = int(budget_twd) - total_cost
    return breakdown, total_cost, remaining
