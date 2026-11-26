"""选品因子模型（横截面打分）。

量化选品分两个阶段：
  阶段一（本项目当前）：横截面打分。把 «利润空间 / 供给拥挤 / 供应商质量 / 服务保障 / 库存真实性»
                        量化成 0–100 分，把「凭感觉挑」变成「按分数排」。
  阶段二（有订单之后）：结果回测。用真实曝光/成交/退款回填，算每个因子的 IC（信息系数），
                        淘汰无效因子。没有回测的打分只是排序，不是量化。

因子来源（都有实测字段支撑）：
  加价倍数 = 保底零售价 / 成本价        ← getGoodsDetail.skuList[].supplierConfig
  同款数   = sameProductCount           ← getGoodsDetail 顶层
  供应商分 ← supplierInfo.basicInfo/statInfo
  服务保障 ← extraService.sevenDayReturn / freightInsurance / payAfterUse
  库存     ← stockCount / salesCount
"""
from __future__ import annotations

import pandas as pd

from . import db

WEIGHTS = {
    "加价空间": 30,
    "供应商质量": 25,
    "服务保障": 15,
    "供给稀缺": 15,
    "库存真实性": 15,
}


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce").fillna(0)


def build(conn, cfg: dict) -> pd.DataFrame:
    goods = pd.DataFrame(db.query(conn, "select * from source_goods"))
    if goods.empty:
        return goods
    econ = pd.DataFrame(db.query(conn, "select * from goods_econ"))
    sup = pd.DataFrame(db.query(conn, "select * from suppliers"))

    df = goods.copy()
    if not econ.empty:
        df = df.merge(econ.drop(columns=["seen_at"], errors="ignore"),
                      on="goods_id", how="left")
    else:
        for c in ("cost_fen", "suggest_retail_fen", "lowest_retail_fen",
                  "same_product_count", "sku_count"):
            df[c] = 0
    for c in ("cost_fen", "suggest_retail_fen", "lowest_retail_fen",
              "same_product_count", "sku_count"):
        if c not in df.columns:
            df[c] = 0

    if not sup.empty:
        df = df.merge(
            sup[["supplier_appid", "supplier_name", "supply_score_raw",
                 "goods_score_raw", "after_sale_score_raw", "logistics_score_raw",
                 "on_time_rate_raw", "delivery_48h_rate_raw", "online_goods_count"]],
            on="supplier_appid", how="left")

    cost = _num(df["cost_fen"])
    lowest = _num(df["lowest_retail_fen"])
    same = _num(df["same_product_count"])
    sales = _num(df["sales_count"])
    stock = _num(df["stock_count"])

    # ---- 因子 1：加价空间（保底零售 / 成本，1.5 倍起步，4 倍满分）----
    mult = (lowest / cost).where(cost > 0)
    df["加价倍数"] = mult.round(2)
    f_margin = ((mult - 1.5) / 2.5).clip(0, 1).fillna(0)

    # ---- 因子 2：供应商质量（加权综合分 / 5）----
    if "supply_score_raw" in df.columns:
        s_composite = _num(df["supply_score_raw"]) / 10000
        s_goods = _num(df["goods_score_raw"]) / 10000
        s_after = _num(df["after_sale_score_raw"]) / 10000
        s_logi = _num(df["logistics_score_raw"]) / 10000
        f_supplier = (s_composite * 0.4 + s_goods * 0.25 + s_after * 0.2 + s_logi * 0.15) / 5
    else:
        f_supplier = pd.Series([0] * len(df), index=df.index)

    # ---- 因子 3：服务保障（3 项各 1 分）----
    f_service = (
        (_num(df["seven_day_return"]) > 0).astype(int)
        + (_num(df["freight_insurance"]) > 0).astype(int)
        + (_num(df["pay_after_use"]) > 0).astype(int)
    ) / 3

    # ---- 因子 4：供给稀缺（同款越少越好）----
    f_scarce = 1 / (1 + same / 10)

    # ---- 因子 5：库存真实性（30 天能卖完的库存最健康；零动销高库存可疑）----
    daily = sales / 7
    cover_days = (stock / daily).where(daily > 0)
    f_stock = pd.Series([0.5] * len(df), index=df.index)
    f_stock = f_stock.where(daily <= 0, 0.2)                 # 零动销：中性偏低
    healthy = (cover_days >= 7) & (cover_days <= 90)
    f_stock = f_stock.mask(healthy, 1.0)
    f_stock = f_stock.mask((cover_days > 0) & (cover_days < 7), 0.3)   # 备货太薄，易断货
    f_stock = f_stock.mask(stock <= 0, 0.0)

    df["_f1"], df["_f2"], df["_f3"] = f_margin, f_supplier, f_service
    df["_f4"], df["_f5"] = f_scarce, f_stock

    df["综合分"] = (
        f_margin * WEIGHTS["加价空间"]
        + f_supplier * WEIGHTS["供应商质量"]
        + f_service * WEIGHTS["服务保障"]
        + f_scarce * WEIGHTS["供给稀缺"]
        + f_stock * WEIGHTS["库存真实性"]
    ).round(1)

    # ---- 展示列 ----
    df["最低价"] = (df["min_price_fen"] / 100).round(2)
    df["成本"] = (cost / 100).round(2)
    df["保底零售"] = (lowest / 100).round(2)
    df["建议零售"] = (df["suggest_retail_fen"] / 100).round(2)
    df["同款数"] = same.astype(int)
    df["库存"] = stock.astype(int)
    df["7日销量"] = sales.astype(int)

    # ---- 判定 ----
    has_econ = cost > 0
    df["判定"] = "缺数据"
    df.loc[~has_econ, "判定"] = "缺经济数据·需打开详情页"
    ok = has_econ & (mult >= 2.0) & (stock > 0)
    df.loc[ok & (df["综合分"] >= 70), "判定"] = "优先试单"
    df.loc[ok & (df["综合分"] >= 60) & (df["综合分"] < 70), "判定"] = "观察"
    df.loc[ok & (df["综合分"] < 60), "判定"] = "放弃"
    df.loc[has_econ & (mult < 2.0), "判定"] = "利润不足"
    df.loc[has_econ & (same > 50), "判定"] = "同款过多"

    return df.sort_values(["综合分", "7日销量"], ascending=False)


def summary(df: pd.DataFrame) -> str:
    if df.empty:
        return "货源库为空，请先导入 HAR"
    lines = []
    total = len(df)
    for label in ("优先试单", "观察", "缺经济数据·需打开详情页", "利润不足", "同款过多", "放弃"):
        n = int((df["判定"] == label).sum())
        if n:
            lines.append(f"  {label:<28}{n:>3} / {total}")
    return "\n".join(lines)