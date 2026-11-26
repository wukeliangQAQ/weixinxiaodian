"""官方开放平台客户端（骨架）。

这里只保留「能拿到 AppID/AppSecret 就能跑」的最小实现思路，
不实现签名细节，因为微信小店开放平台的签名算法需要按官方文档核对：
https://developers.weixin.qq.com/doc/store/

原则：所有自动化操作（上架、改价、发货回填）都走这里，不走后台 shop-faas 接口。
"""
from __future__ import annotations

import os
from dataclasses import dataclass

import requests


@dataclass
class StoreClient:
    appid: str = ""
    secret: str = ""
    base_url: str = "https://api.weixin.qq.com"

    @classmethod
    def from_env(cls) -> "StoreClient":
        return cls(
            appid=os.getenv("XD_APPID", ""),
            secret=os.getenv("XD_APPSECRET", ""),
        )

    @property
    def configured(self) -> bool:
        return bool(self.appid and self.secret)

    def access_token(self) -> str:
        if not self.configured:
            raise RuntimeError("未配置 XD_APPID / XD_APPSECRET，请放到 .env")
        r = requests.get(
            f"{self.base_url}/cgi-bin/token",
            params={"grant_type": "client_credential",
                    "appid": self.appid, "secret": self.secret},
            timeout=15,
        )
        r.raise_for_status()
        data = r.json()
        if "access_token" not in data:
            raise RuntimeError(f"获取 access_token 失败: {data.get('errmsg', data)}")
        return data["access_token"]

    # ---- 以下为待实现的方法占位，接口路径/参数以官方文档为准 ----
    def list_products(self, page: int = 1, size: int = 20):
        raise NotImplementedError("接开放平台商品列表接口后实现")

    def list_orders(self, start: str, end: str):
        raise NotImplementedError("接开放平台订单接口后实现（需订单权限）")

    def ship_order(self, order_id: str, company: str, tracking_no: str):
        raise NotImplementedError("接开放平台发货接口后实现")