"""CSV 手工导入：不依赖抓包，人肉维护商品表。

用途：官方货源代发模式下，商品由后台「一键上架」产生，
      没法自动采集时，用一张 CSV 记录自己在卖什么、成本多少、卖多少。
      每周更新一次，报表和毛利就能继续跑。

金额单位：CSV 里填「元」，入库自动转「分」。
"""
from __future__ import annotations

import csv
from pathlib import Path

from ..models import MyProduct, SourceGoods

PRODUCT_FIELDS = [
    "product_id", "title", "category", "sale_yuan", "cost_yuan",
    "suggest_retail_yuan", "lowest_retail_yuan", "stock", "sku_code", "status",
]

GOODS_FIELDS = [
    "goods_id", "goods_name", "min_price_yuan", "sales_count", "stock_count",
    "supplier_appid", "category",
]


def _fen(v) -> int:
    try:
        return int(round(float(str(v).strip() or 0) * 100))
    except (TypeError, ValueError):
        return 0


def _int(v) -> int:
    try:
        return int(float(str(v).strip() or 0))
    except (TypeError, ValueError):
        return 0


def read_products(path: str | Path) -> list[dict]:
    rows = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if not (r.get("product_id") or "").strip():
                continue
            rows.append(MyProduct(
                product_id=_int(r.get("product_id")),
                title=(r.get("title") or "").strip(),
                category=(r.get("category") or "").strip(),
                sale_fen=_fen(r.get("sale_yuan")),
                cost_fen=_fen(r.get("cost_yuan")),
                suggest_retail_fen=_fen(r.get("suggest_retail_yuan")),
                lowest_retail_fen=_fen(r.get("lowest_retail_yuan")),
                stock=_int(r.get("stock")),
                sku_code=(r.get("sku_code") or "").strip(),
                status=_int(r.get("status")),
            ).dict())
    return rows


def read_goods(path: str | Path) -> list[dict]:
    rows = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if not (r.get("goods_id") or "").strip():
                continue
            rows.append(SourceGoods(
                goods_id=_int(r.get("goods_id")),
                goods_name=(r.get("goods_name") or "").strip(),
                min_price_fen=_fen(r.get("min_price_yuan")),
                sales_count=_int(r.get("sales_count")),
                stock_count=_int(r.get("stock_count")),
                supplier_appid=(r.get("supplier_appid") or "").strip(),
                category=(r.get("category") or "").strip(),
                source="csv",
            ).dict())
    return rows


def write_template(path: str | Path, products=True) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = PRODUCT_FIELDS if products else GOODS_FIELDS
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        if products:
            w.writerow({
                "product_id": "10001982607352",
                "title": "[网红吐舌奶蛙勺] 示例行，可删",
                "category": "厨具>餐具>刀/叉/勺",
                "sale_yuan": "12.90",
                "cost_yuan": "3.35",
                "suggest_retail_yuan": "5.90",
                "lowest_retail_yuan": "14.90",
                "stock": "9999",
                "sku_code": "wj-勺子-长舌头奶蛙",
                "status": "1",
            })
    return path