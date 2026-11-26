"""HAR 解析器。

设计原则：
1. 只读业务字段，cookie / token / uin / 请求头一律丢弃，不入库。
2. 只保存 URL 的 path（去掉 query），避免把登录态写进数据库。
3. 解析是幂等的：同一份 HAR 导入多次结果一致。

支持的接口（微信小店后台 shop-faas）：
  supplyMarket/globalSearchGoods      -> 货源搜索结果
  supplyMarket/getGoodsRecommendList  -> 热榜 + 同款比价
  supplyMarket/getGoodsDetail         -> 货源详情 + 供应商画像
  goods/getSupplyProduct              -> 一键上架时拉取的货源商品
  goods/upProductV2                   -> 自己上架成功的商品（读请求体）
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlparse

from ..models import (
    ApiCall, GoodsEcon, MyProduct, PriceCompare, RankItem, SourceGoods, Supplier,
)

API_HOSTS = ("store.weixin.qq.com",)


def _jget(obj: Any, *path, default=None):
    cur = obj
    for key in path:
        if isinstance(cur, dict):
            cur = cur.get(key)
        elif isinstance(cur, list) and isinstance(key, int) and -len(cur) <= key < len(cur):
            cur = cur[key]
        else:
            return default
        if cur is None:
            return default
    return cur


def _loads(text: str | None) -> Any:
    if not text:
        return None
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None


def _extra_flag(extra: dict | None, key: str) -> int:
    return int(_jget(extra, key, default=0) or 0)


class HarImporter:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.calls: list[ApiCall] = []
        self.goods: dict[int, SourceGoods] = {}
        self.suppliers: dict[str, Supplier] = {}
        self.products: dict[int, MyProduct] = {}
        self.ranks: dict[tuple, RankItem] = {}
        self.compares: dict[tuple, PriceCompare] = {}
        self.econ: dict[int, GoodsEcon] = {}
        self.entries = 0

    # ---------- 主流程 ----------
    def run(self) -> "HarImporter":
        with self.path.open("r", encoding="utf-8") as f:
            har = json.load(f)
        entries = har.get("log", {}).get("entries", [])
        self.entries = len(entries)
        for e in entries:
            self._entry(e)
        return self

    def _entry(self, e: dict) -> None:
        req = e.get("request", {}) or {}
        url = req.get("url", "")
        host = urlparse(url).netloc
        if host not in API_HOSTS:
            return
        path = urlparse(url).path
        resp = e.get("response", {}) or {}
        self.calls.append(ApiCall(
            ts=e.get("startedDateTime", ""),
            host=host,
            path=path,
            method=req.get("method", ""),
            status=int(resp.get("status") or 0),
            ms=int(e.get("time") or 0),
            size=int(((resp.get("content") or {}).get("text") or "").__len__()),
        ))

        if "supplyMarket/globalSearchGoods" in path:
            self._search(_loads((resp.get("content") or {}).get("text")))
        elif "supplyMarket/getGoodsRecommendList" in path:
            self._recommend(_loads((resp.get("content") or {}).get("text")))
        elif "supplyMarket/getGoodsDetail" in path:
            self._detail(_loads((resp.get("content") or {}).get("text")))
        elif "goods/getSupplyProduct" in path:
            self._supply_product(_loads((resp.get("content") or {}).get("text")))
        elif "goods/upProductV2" in path:
            self._up_product(req, _loads((resp.get("content") or {}).get("text")))

    # ---------- 各接口 ----------
    def _search(self, data: Any) -> None:
        for it in _jget(data, "items", default=[]) or []:
            gid = _jget(it, "goodsId")
            if not gid:
                continue
            extra = _jget(it, "extraService", default={}) or {}
            self.goods[int(gid)] = SourceGoods(
                goods_id=int(gid),
                goods_name=_jget(it, "goodsName", default="") or "",
                min_price_fen=int(_jget(it, "minSkuPrice", default=0) or 0),
                sales_count=int(_jget(it, "salesCount", default=0) or 0),
                stock_count=int(_jget(it, "stockCount", default=0) or 0),
                supplier_appid=_jget(it, "supplierAppid", default="") or "",
                delivery_free_type=int(_jget(it, "deliveryFreeType", default=0) or 0),
                delivery_time_type=int(_jget(it, "deliveryTimeType", default=0) or 0),
                seven_day_return=_extra_flag(extra, "sevenDayReturn"),
                freight_insurance=_extra_flag(extra, "freightInsurance"),
                pay_after_use=_extra_flag(extra, "payAfterUse"),
                goods_img=_jget(it, "goodsImgUrl", default="") or "",
            )

    def _recommend(self, data: Any) -> None:
        for it in _jget(data, "items", default=[]) or []:
            r = _jget(it, "rankItem", default={}) or {}
            pid = _jget(r, "productId")
            if pid:
                key = (_jget(r, "rankKey", default="") or "",
                       _jget(r, "period", default="") or "",
                       str(_jget(r, "ds", default="") or ""),
                       int(pid))
                self.ranks[key] = RankItem(
                    rank_key=key[0], period=key[1], ds=key[2],
                    rank_no=int(_jget(r, "rankNo", default=0) or 0),
                    product_id=int(pid),
                    product_name=_jget(r, "productName", default="") or "",
                    first_cate=_jget(r, "firstCateName", default="") or "",
                    second_cate=_jget(r, "secondCateName", default="") or "",
                    last_cate=_jget(r, "lastCateName", default="") or "",
                    price_min_fen=int(_jget(r, "salePriceMin", default=0) or 0),
                    price_max_fen=int(_jget(r, "salePriceMax", default=0) or 0),
                    order_cnt=int(_jget(r, "orderCnt", default=0) or 0),
                    commission_ratio_raw=int(_jget(r, "commissionRatio", default=0) or 0),
                    growth_rate_raw=int(_jget(r, "growthRate", default=0) or 0),
                    league_gmv_ratio_raw=int(_jget(r, "leagueGmvRatio", default=0) or 0),
                )
            sim = _jget(it, "topSimilarProduct", default={}) or {}
            sid = _jget(sim, "productId")
            if pid and sid:
                k = (int(pid), int(sid))
                self.compares[k] = PriceCompare(
                    base_product_id=int(pid),
                    similar_product_id=int(sid),
                    similar_title=_jget(sim, "title", default="") or "",
                    similar_price_fen=int(_jget(sim, "salePrice", default=0) or 0),
                    supplier_name=_jget(sim, "supplierName", default="") or "",
                    supplier_avatar=_jget(sim, "supplierAvatarUrl", default="") or "",
                )

    def _detail(self, data: Any) -> None:
        cur = _jget(data, "currentGoods", default={}) or {}
        gid = _jget(cur, "goodsId")
        if gid:
            extra = _jget(cur, "extraService", default={}) or {}
            self.goods[int(gid)] = SourceGoods(
                goods_id=int(gid),
                goods_name=_jget(cur, "goodsName", default="") or "",
                min_price_fen=int(_jget(cur, "minSkuPrice", default=0) or 0),
                sales_count=int(_jget(cur, "salesCount", default=0) or 0),
                stock_count=int(_jget(cur, "stockCount", default=0) or 0),
                supplier_appid=_jget(cur, "supplierAppid", default="") or "",
                delivery_free_type=int(_jget(cur, "deliveryFreeType", default=0) or 0),
                delivery_time_type=int(_jget(cur, "deliveryTimeType", default=0) or 0),
                seven_day_return=_extra_flag(extra, "sevenDayReturn"),
                freight_insurance=_extra_flag(extra, "freightInsurance"),
                pay_after_use=_extra_flag(extra, "payAfterUse"),
                goods_img=_jget(cur, "goodsImgUrl", default="") or "",
            )

        detail = _jget(data, "goodsDetail", default={}) or {}
        skus = _jget(detail, "skuList", default=[]) or []
        if gid and skus:
            si = _jget(skus[0], "productSkuInfo", default={}) or {}
            cfg = _jget(si, "supplierConfig", default={}) or {}
            self.econ[int(gid)] = GoodsEcon(
                goods_id=int(gid),
                cost_fen=int(_jget(cfg, "costPrice", default=0) or 0),
                suggest_retail_fen=int(_jget(cfg, "suggestRetailPrice", default=0) or 0),
                lowest_retail_fen=int(_jget(cfg, "lowestRetailPrice", default=0) or 0),
                same_product_count=int(_jget(data, "sameProductCount", default=0) or 0),
                leaf_cat_id=int(_jget(detail, "leafCatId", default=0) or 0),
                sku_count=len(skus),
            )

        info = _jget(data, "supplierInfo", default={}) or {}
        basic = _jget(info, "basicInfo", default={}) or {}
        stat = _jget(info, "statInfo", default={}) or {}
        sub = _jget(basic, "subScores", default={}) or {}
        appid = _jget(basic, "supplierAppid")
        if appid:
            self.suppliers[str(appid)] = Supplier(
                supplier_appid=str(appid),
                supplier_name=_jget(basic, "supplierName", default="") or "",
                supply_score_raw=int(_jget(basic, "supplyScore", default=0) or 0),
                goods_score_raw=int(_jget(sub, "goodsScore", default=0) or 0),
                after_sale_score_raw=int(_jget(sub, "afterSaleScore", default=0) or 0),
                logistics_score_raw=int(_jget(sub, "logisticsScore", default=0) or 0),
                on_time_rate_raw=int(_jget(stat, "onTimeDeliveryRate", default=0) or 0),
                delivery_48h_rate_raw=int(_jget(stat, "delivery_48hRate", default=0) or 0),
                delivery_order_count=int(_jget(stat, "deliveryOrderCount", default=0) or 0),
                online_goods_count=int(_jget(stat, "onlineGoodsCount", default=0) or 0),
                partner_shop_count=int(_jget(stat, "partnerShopCount", default=0) or 0),
                main_category=_jget(stat, "mainCategoryName", default="") or "",
                total_sales_amount=int(_jget(stat, "totalSalesAmount", default=0) or 0),
            )

    def _supply_product(self, data: Any) -> None:
        """一键上架时拉取的货源商品，补齐价格与 SKU 信息。"""
        p = _jget(data, "product", default={}) or {}
        pid = _jget(p, "productKey", "productId")
        if not pid:
            return
        skus = _jget(p, "productSkus", default=[]) or []
        prices = []
        for s in skus:
            v = _jget(s, "productSkuInfo", "salePrice")
            if isinstance(v, (int, float)):
                prices.append(int(v))
        g = self.goods.get(int(pid)) or SourceGoods(goods_id=int(pid))
        if prices:
            g.min_price_fen = min(prices)
            g.max_price_fen = max(prices)
        if skus:
            si0 = _jget(skus[0], "productSkuInfo", default={}) or {}
            cfg = _jget(si0, "supplierConfig", default={}) or {}
            if _jget(cfg, "costPrice"):
                self.econ[int(pid)] = GoodsEcon(
                    goods_id=int(pid),
                    cost_fen=int(_jget(cfg, "costPrice", default=0) or 0),
                    suggest_retail_fen=int(_jget(cfg, "suggestRetailPrice", default=0) or 0),
                    lowest_retail_fen=int(_jget(cfg, "lowestRetailPrice", default=0) or 0),
                    sku_count=len(skus),
                )
        g.goods_name = g.goods_name or (_jget(p, "info", "title", default="") or "")
        cats = _jget(p, "info", "category", default=[]) or []
        if cats and not g.category:
            g.category = str(_jget(cats[0], "catId", default="") or "")
        self.goods[int(pid)] = g

    def _up_product(self, req: dict, resp: Any) -> None:
        """上架成功的商品：数据在请求体的 data 字段（JSON 字符串）。"""
        body = _loads(((req.get("postData") or {}).get("text")))
        data_str = _jget(body, "data") if isinstance(body, dict) else None
        payload = _loads(data_str) if isinstance(data_str, str) else data_str
        product = _jget(payload, "product", default={}) or {}
        pid = _jget(resp, "productId") or _jget(product, "productKey", "productId")
        if not pid:
            return
        info = _jget(product, "info", default={}) or {}
        skus = _jget(product, "productSkus", default=[]) or []
        sale, cost, suggest, lowest, stock, sku_code = 0, 0, 0, 0, 0, ""
        if skus:
            si = _jget(skus[0], "productSkuInfo", default={}) or {}
            sale = int(_jget(si, "salePrice", default=0) or 0)
            cost = int(_jget(si, "supplierConfig", "costPrice", default=0) or 0)
            suggest = int(_jget(si, "supplierConfig", "suggestRetailPrice", default=0) or 0)
            lowest = int(_jget(si, "supplierConfig", "lowestRetailPrice", default=0) or 0)
            stock = int(_jget(si, "stockInfo", "stockNum", default=0) or 0)
            sku_code = _jget(si, "skuCode", default="") or ""
        cats = _jget(info, "category", default=[]) or []
        self.products[int(pid)] = MyProduct(
            product_id=int(pid),
            title=_jget(info, "title", default="") or "",
            category=str(_jget(cats[0], "catId", default="") or "") if cats else "",
            sale_fen=sale, cost_fen=cost,
            suggest_retail_fen=suggest, lowest_retail_fen=lowest,
            stock=stock, sku_code=sku_code,
            source_goods_id=int(_jget(product, "productKey", "originProductId", default=0) or 0),
        )

    # ---------- 输出 ----------
    def summary(self) -> dict:
        return {
            "entries": self.entries,
            "calls": len(self.calls),
            "goods": len(self.goods),
            "suppliers": len(self.suppliers),
            "products": len(self.products),
            "ranks": len(self.ranks),
            "compares": len(self.compares),
            "econ": len(self.econ),
        }