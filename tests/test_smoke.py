"""冒烟测试：不联网，直接校验已导入的数据库与派生视图。

运行：
    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from xiaodian import config, db  # noqa: E402


class SmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = config.load()
        cls.conn = db.connect(cls.cfg["paths"]["db"])
        db.init_schema(cls.conn)

    def test_views_exist(self):
        rows = db.query(
            self.conn,
            "select name from sqlite_master where type='view' order by name")
        names = {r["name"] for r in rows}
        self.assertTrue({"v_goods", "v_suppliers", "v_products"} <= names, names)

    def test_goods_price_positive(self):
        rows = db.query(self.conn, "select min_price_yuan from v_goods")
        self.assertTrue(rows, "货源库为空，请先导入 HAR")
        for r in rows:
            self.assertGreaterEqual(r["min_price_yuan"], 0)

    def test_supplier_score_range(self):
        rows = db.query(self.conn, "select supply_score from v_suppliers")
        for r in rows:
            self.assertGreaterEqual(r["supply_score"], 0)
            self.assertLessEqual(r["supply_score"], 5)

    def test_product_margin(self):
        rows = db.query(
            self.conn,
            "select title, sale_yuan, cost_yuan from v_products where sale_yuan > 0")
        for r in rows:
            self.assertGreater(r["sale_yuan"], r["cost_yuan"],
                               f"{r['title']} 售价低于成本")

    def test_no_token_leaked(self):
        """接口表只能存 path，不能带 query（防止 token 落库）。"""
        rows = db.query(self.conn, "select path from api_calls limit 500")
        for r in rows:
            self.assertNotIn("token=", r["path"].lower())
            self.assertNotIn("sessionid", r["path"].lower())

    def test_no_cookie_column(self):
        cols = db.query(self.conn, "pragma table_info(api_calls)")
        names = {c["name"] for c in cols}
        self.assertFalse({"cookie", "headers", "authorization"} & names, names)


if __name__ == "__main__":
    unittest.main(verbosity=2)