"""数据模型。

统一口径：
- 金额一律为「分」(int)
- 评分/比率一律为「万分制」(int)，10000 = 100% 或 5.00 分
"""
from __future__ import annotations

from dataclasses import dataclass, asdict, field
from typing import Any


SCORE_DIV = 10000.0
FEN_DIV = 100.0


def to_yuan(fen: int | None) -> float | None:
    return round(fen / FEN_DIV, 2) if fen is not None else None


def to_score(raw: int | None) -> float | None:
    return round(raw / SCORE_DIV, 2) if raw is not None else None


def to_rate(raw: int | None) -> float | None:
    return round(raw / SCORE_DIV, 4) if raw is not None else None


@dataclass
class SourceGoods:
    goods_id: int
    goods_name: str = ""
    min_price_fen: int = 0
    max_price_fen: int = 0
    sales_count: int = 0
    stock_count: int = 0
    supplier_appid: str = ""
    delivery_free_type: int = 0
    delivery_time_type: int = 0
    seven_day_return: int = 0
    freight_insurance: int = 0
    pay_after_use: int = 0
    goods_img: str = ""
    category: str = ""
    source: str = "har"
    seen_at: str = ""

    def dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Supplier:
    supplier_appid: str
    supplier_name: str = ""
    supply_score_raw: int = 0
    goods_score_raw: int = 0
    after_sale_score_raw: int = 0
    logistics_score_raw: int = 0
    on_time_rate_raw: int = 0
    delivery_48h_rate_raw: int = 0
    delivery_order_count: int = 0
    online_goods_count: int = 0
    partner_shop_count: int = 0
    main_category: str = ""
    total_sales_amount: int = 0
    seen_at: str = ""

    def dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MyProduct:
    product_id: int
    title: str = ""
    category: str = ""
    sale_fen: int = 0
    cost_fen: int = 0
    suggest_retail_fen: int = 0
    lowest_retail_fen: int = 0
    stock: int = 0
    sku_code: str = ""
    status: int = 0
    source_goods_id: int = 0
    seen_at: str = ""

    def dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ApiCall:
    ts: str
    host: str
    path: str
    method: str
    status: int
    ms: int
    size: int

    def dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RankItem:
    rank_key: str
    period: str
    ds: str
    rank_no: int
    product_id: int
    product_name: str
    first_cate: str
    second_cate: str
    last_cate: str
    price_min_fen: int
    price_max_fen: int
    order_cnt: int
    commission_ratio_raw: int
    growth_rate_raw: int
    league_gmv_ratio_raw: int

    def dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PriceCompare:
    base_product_id: int
    similar_product_id: int
    similar_title: str
    similar_price_fen: int
    supplier_name: str
    supplier_avatar: str = ""

    def dict(self) -> dict[str, Any]:
        return asdict(self)
@dataclass
class GoodsEcon:
    """货源的经济性数据，只有打开货源详情页才会有。"""
    goods_id: int
    cost_fen: int = 0
    suggest_retail_fen: int = 0
    lowest_retail_fen: int = 0
    same_product_count: int = 0
    leaf_cat_id: int = 0
    sku_count: int = 0
    seen_at: str = ""

    def dict(self) -> dict[str, Any]:
        return asdict(self)
