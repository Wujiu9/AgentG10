"""Verified Taipei admission prices, unknown-price fallback, and cost calculation helpers."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal

from core.contracts import CostBreakdown, CostLine, PriceItem

TAIPEI_TZ = timezone(timedelta(hours=8))
LAST_VERIFIED_AT = datetime(2026, 11, 26, 20, 0, 0, tzinfo=TAIPEI_TZ)

_VERIFIED_TICKET_RECORDS: list[dict] = [
    {
        "ids": {"taipei_npm", "taipei_107", "npm"},
        "keywords": ("國立故宮博物院", "故宮博物院"),
        "amount_twd": 150,
        "source_url": "https://www.npm.gov.tw/Articles.aspx?sno=03000060&l=1",
        "note": "官方公告國人優惠參觀券 NT$150/人（外籍普通券 NT$350/人）",
    },
    {
        "ids": {"taipei_zoo", "taipei_110", "zoo"},
        "keywords": ("臺北市立動物園", "台北市立動物園", "木柵動物園"),
        "amount_twd": 100,
        "source_url": "https://www.zoo.gov.taipei/cp.aspx?n=125620A24C217E2B",
        "note": "官方公告一般民眾全票 NT$100/人（臺北市民 NT$60/人）",
    },
    {
        "ids": {"taipei_ntm", "ntm"},
        "keywords": ("國立臺灣博物館", "國立台灣博物館"),
        "amount_twd": 30,
        "source_url": "https://www.ntm.gov.tw/content_150.html",
        "note": "官方公告本館暨古生物館全票 NT$30/人",
    },
    {
        "ids": {"taipei_tfam", "tfam"},
        "keywords": ("臺北市立美術館", "台北市立美術館"),
        "amount_twd": 30,
        "source_url": "https://www.tfam.museum/Common/editor.aspx?id=26",
        "note": "官方公告普通票 NT$30/人",
    },
    {
        "ids": {"taipei_cksmh", "cksmh"},
        "keywords": ("國立中正紀念堂", "中正紀念堂"),
        "amount_twd": 0,
        "source_url": "https://www.cksmh.gov.tw/content_83.html",
        "note": "官方公告常設展與園區免費參觀（特展另計）",
    },
    {
        "ids": {"taipei_moca", "moca"},
        "keywords": ("台北當代藝術館", "臺北當代藝術館"),
        "amount_twd": 100,
        "source_url": "https://www.moca.taipei/tw/Visit",
        "note": "官方公告一般門票 NT$100/人",
    },
]


def lookup_verified_admission(attraction_id: str, attraction_name: str = "") -> PriceItem | None:
    """比對官方已查證票價表，查不到時回傳 None。"""
    key_id = (attraction_id or "").strip().lower()
    key_name = (attraction_name or "").strip()

    for rec in _VERIFIED_TICKET_RECORDS:
        if key_id in rec["ids"] or any(kw in key_name for kw in rec["keywords"]) or any(
            kw in attraction_id for kw in rec["keywords"]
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
    return None


def get_price_info(attraction_id: str) -> list[PriceItem]:
    """依景點 ID（或名稱）回傳票價資訊清單；無可靠資料時回傳 unknown/null，不可當作 0 元。"""
    verified = lookup_verified_admission(attraction_id, attraction_id)
    if verified is not None:
        return [verified]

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
) -> PriceItem:
    """提供明確標註估算依據的交通、餐飲與住宿預估單價（非即時店家報價）。"""
    if category == "transport":
        amount = 120 if strategy == "economy" else 200
        note = (
            "估算假設：捷運與公車為主，每人每日 NT$120（非即時路線票價）"
            if strategy == "economy"
            else "估算假設：捷運、公車與偶爾短程轉乘，每人每日 NT$200（非即時路線票價）"
        )
        return PriceItem(category="transport", amount_twd=amount, unit="person", evidence="estimated", note=note)

    if category == "food":
        amount = 450 if strategy == "economy" else 750
        note = (
            "估算假設：經濟型餐飲配額，每人每日 NT$450（非特定商家即時報價）"
            if strategy == "economy"
            else "估算假設：均衡型餐飲配額，每人每日 NT$750（非特定商家即時報價）"
        )
        return PriceItem(category="food", amount_twd=amount, unit="person", evidence="estimated", note=note)

    amount = 1600 if strategy == "economy" else 2600
    note = (
        "估算假設：經濟型住宿預算配額，每晚 NT$1,600（全團共用房型假設，非訂房網即時報價）"
        if strategy == "economy"
        else "估算假設：均衡型住宿預算配額，每晚 NT$2,600（全團共用房型假設，非訂房網即時報價）"
    )
    return PriceItem(category="lodging", amount_twd=amount, unit="night", evidence="estimated", note=note)


def build_cost_line(
    line_id: str,
    label: str,
    price: PriceItem,
    party_size: int,
    days: int,
    *,
    quantity_override: int | None = None,
) -> CostLine:
    """依計價單位自動換算數量與小計；若單價未知則小計為 None。"""
    if quantity_override is not None:
        quantity = int(quantity_override)
    elif price.unit == "person":
        quantity = int(party_size)
    elif price.unit == "night":
        quantity = max(1, int(days) - 1)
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
