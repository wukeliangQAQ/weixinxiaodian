"""量化指标。

所有金额在库里是「分」，这里统一派生出「元」列用于展示。
"""
from __future__ import annotations

import pandas as pd

from . import db


def load(conn) -> dict[str, pd.DataFrame]:
    dfs = {
        name: pd.DataFrame(db.query(conn, f"select * from {name}"))
        for name in ("source_goods", "suppliers", "my_products", "rank_items",
                     "price_compare", "api_calls", "import_log")
    }
    return dfs


def decorate_goods(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    df = df.copy()
    df["min_price_yuan"] = (df["min_price_fen"] / 100).round(2)
    df["max_price_yuan"] = (df["max_price_fen"] / 100).round(2)
    df["stock_wan"] = (df["stock_count"] / 10000).round(2)
    return df


def decorate_suppliers(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    df = df.copy()
    df["综合分"] = (df["supply_score_raw"] / 10000).round(2)
    df["商品分"] = (df["goods_score_raw"] / 10000).round(2)
    df["售后分"] = (df["after_sale_score_raw"] / 10000).round(2)
    df["物流分"] = (df["logistics_score_raw"] / 10000).round(2)
    df["准时发货率"] = (df["on_time_rate_raw"] / 10000).round(4)
    df["48h发货率"] = (df["delivery_48h_rate_raw"] / 10000).round(4)
    # 加权综合：稳定性优先，售后其次
    df["选品评分"] = (
        df["综合分"] * 0.40 + df["商品分"] * 0.25
        + df["售后分"] * 0.20 + df["物流分"] * 0.15
    ).round(3)
    return df


def products_margin(df: pd.DataFrame, pricing: dict) -> pd.DataFrame:
    """单品利润模型：利润 = 售价 - 成本 - 平台费 - 售后损耗 - 运费。"""
    if df.empty:
        return df
    fee_rate = float(pricing.get("platform_fee_rate", 0.01))
    loss_rate = float(pricing.get("after_sale_loss_rate", 0.05))
    ship = int(pricing.get("shipping_cost_fen", 0))

    df = df.copy()
    df["售价"] = (df["sale_fen"] / 100).round(2)
    df["成本"] = (df["cost_fen"] / 100).round(2)
    df["建议零售"] = (df["suggest_retail_fen"] / 100).round(2)
    df["最低零售"] = (df["lowest_retail_fen"] / 100).round(2)
    df["平台费"] = (df["sale_fen"] * fee_rate / 100).round(2)
    df["售后损耗"] = (df["sale_fen"] * loss_rate / 100).round(2)
    df["运费"] = round(ship / 100, 2)
    df["单件利润"] = (
        df["sale_fen"] - df["cost_fen"]
        - df["sale_fen"] * fee_rate - df["sale_fen"] * loss_rate - ship
    ) / 100
    df["单件利润"] = df["单件利润"].round(2)
    df["利润率"] = (df["单件利润"] / df["售价"].replace(0, pd.NA)).round(4)
    # 相对供应商建议零售价的加价空间
    df["高于建议价"] = (df["sale_fen"] - df["suggest_retail_fen"]) / 100
    return df


def mark_opportunity(goods: pd.DataFrame, sel: dict) -> pd.DataFrame:
    """按选品门槛给货源打标：价格区间 / 有销量 / 库存充足 / 有服务。"""
    if goods.empty:
        return goods
    df = goods.copy()
    lo, hi = int(sel.get("price_min_fen", 1000)), int(sel.get("price_max_fen", 6000))
    df["在价格带"] = df["min_price_fen"].between(lo, hi)
    df["有动销"] = df["sales_count"] > 0
    df["库存充足"] = df["stock_count"] > 100
    df["有运费险"] = df["freight_insurance"] > 0
    df["七天无理由"] = df["seven_day_return"] > 0
    df["机会分"] = (
        df["在价格带"].astype(int) * 40
        + df["有动销"].astype(int) * 25
        + df["库存充足"].astype(int) * 15
        + df["有运费险"].astype(int) * 10
        + df["七天无理由"].astype(int) * 10
    )
    return df.sort_values(["机会分", "sales_count"], ascending=False)


def api_audit(calls: pd.DataFrame, top: int = 15) -> pd.DataFrame:
    """接口审计：哪些接口最慢 / 调用最频繁。"""
    if calls.empty:
        return calls
    g = calls.groupby("path").agg(
        调用次数=("path", "size"),
        总耗时ms=("ms", "sum"),
        平均耗时ms=("ms", "mean"),
        最大耗时ms=("ms", "max"),
    ).round(0).astype(int).reset_index()
    return g.sort_values("总耗时ms", ascending=False).head(top)


def overall(dfs: dict) -> dict:
    goods_df = dfs.get("source_goods", pd.DataFrame())
    sup_df = dfs.get("suppliers", pd.DataFrame())
    prod_df = dfs.get("my_products", pd.DataFrame())
    calls_df = dfs.get("api_calls", pd.DataFrame())
    return {
        "货源条数": int(len(goods_df)),
        "供应商数": int(len(sup_df)),
        "我的商品数": int(len(prod_df)),
        "接口调用数": int(len(calls_df)),
        "货源价格带(元)": (
            f"{goods_df['min_price_fen'].min()/100:.2f} ~ {goods_df['min_price_fen'].max()/100:.2f}"
            if not goods_df.empty else "-"
        ),
        "货源总销量": int(goods_df["sales_count"].sum()) if not goods_df.empty else 0,
    }
