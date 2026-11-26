"""SQLite 存储层。表结构简单、可重复导入（upsert）。"""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS source_goods (
    goods_id          INTEGER PRIMARY KEY,
    goods_name        TEXT,
    min_price_fen     INTEGER,
    max_price_fen     INTEGER,
    sales_count       INTEGER,
    stock_count       INTEGER,
    supplier_appid    TEXT,
    delivery_free_type INTEGER,
    delivery_time_type INTEGER,
    seven_day_return  INTEGER,
    freight_insurance INTEGER,
    pay_after_use     INTEGER,
    goods_img         TEXT,
    category          TEXT,
    source            TEXT,
    seen_at           TEXT
);

CREATE TABLE IF NOT EXISTS suppliers (
    supplier_appid         TEXT PRIMARY KEY,
    supplier_name          TEXT,
    supply_score_raw       INTEGER,
    goods_score_raw        INTEGER,
    after_sale_score_raw   INTEGER,
    logistics_score_raw    INTEGER,
    on_time_rate_raw       INTEGER,
    delivery_48h_rate_raw  INTEGER,
    delivery_order_count   INTEGER,
    online_goods_count     INTEGER,
    partner_shop_count     INTEGER,
    main_category          TEXT,
    total_sales_amount     INTEGER,
    seen_at                TEXT
);

CREATE TABLE IF NOT EXISTS my_products (
    product_id        INTEGER PRIMARY KEY,
    title             TEXT,
    category          TEXT,
    sale_fen          INTEGER,
    cost_fen          INTEGER,
    suggest_retail_fen INTEGER,
    lowest_retail_fen INTEGER,
    stock             INTEGER,
    sku_code          TEXT,
    status            INTEGER,
    source_goods_id   INTEGER,
    seen_at           TEXT
);

CREATE TABLE IF NOT EXISTS api_calls (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      TEXT,
    host    TEXT,
    path    TEXT,
    method  TEXT,
    status  INTEGER,
    ms      INTEGER,
    size    INTEGER
);
CREATE INDEX IF NOT EXISTS idx_api_path ON api_calls(path);

CREATE TABLE IF NOT EXISTS rank_items (
    rank_key              TEXT,
    period                TEXT,
    ds                    TEXT,
    rank_no               INTEGER,
    product_id            INTEGER,
    product_name          TEXT,
    first_cate            TEXT,
    second_cate           TEXT,
    last_cate             TEXT,
    price_min_fen         INTEGER,
    price_max_fen         INTEGER,
    order_cnt             INTEGER,
    commission_ratio_raw  INTEGER,
    growth_rate_raw       INTEGER,
    league_gmv_ratio_raw  INTEGER,
    PRIMARY KEY (rank_key, period, ds, product_id)
);

CREATE TABLE IF NOT EXISTS price_compare (
    base_product_id     INTEGER,
    similar_product_id  INTEGER,
    similar_title       TEXT,
    similar_price_fen   INTEGER,
    supplier_name       TEXT,
    supplier_avatar     TEXT,
    PRIMARY KEY (base_product_id, similar_product_id)
);

CREATE TABLE IF NOT EXISTS import_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    file_name   TEXT,
    imported_at TEXT,
    entries     INTEGER,
    calls       INTEGER,
    goods       INTEGER,
    suppliers   INTEGER,
    products    INTEGER,
    ranks       INTEGER
);

CREATE TABLE IF NOT EXISTS goods_econ (
    goods_id            INTEGER PRIMARY KEY,
    cost_fen            INTEGER,
    suggest_retail_fen  INTEGER,
    lowest_retail_fen   INTEGER,
    same_product_count  INTEGER,
    leaf_cat_id         INTEGER,
    sku_count           INTEGER,
    seen_at             TEXT
);

-- 便于 SQL 直接查询的视图（金额换成元、评分换成分）
CREATE VIEW IF NOT EXISTS v_goods AS
SELECT goods_id, goods_name,
       round(min_price_fen / 100.0, 2) AS min_price_yuan,
       round(max_price_fen / 100.0, 2) AS max_price_yuan,
       sales_count, stock_count, supplier_appid,
       seven_day_return, freight_insurance, pay_after_use, seen_at
FROM source_goods;

CREATE VIEW IF NOT EXISTS v_suppliers AS
SELECT supplier_appid, supplier_name,
       round(supply_score_raw / 10000.0, 2)    AS supply_score,
       round(goods_score_raw / 10000.0, 2)     AS goods_score,
       round(after_sale_score_raw / 10000.0, 2) AS after_sale_score,
       round(logistics_score_raw / 10000.0, 2)  AS logistics_score,
       round(on_time_rate_raw / 10000.0, 4)     AS on_time_rate,
       delivery_order_count, online_goods_count, partner_shop_count, seen_at
FROM suppliers;

CREATE VIEW IF NOT EXISTS v_products AS
SELECT product_id, title,
       round(sale_fen / 100.0, 2)           AS sale_yuan,
       round(cost_fen / 100.0, 2)           AS cost_yuan,
       round(suggest_retail_fen / 100.0, 2) AS suggest_retail_yuan,
       round(lowest_retail_fen / 100.0, 2)  AS lowest_retail_yuan,
       round((sale_fen - cost_fen) / 100.0, 2) AS gross_yuan,
       stock, sku_code, seen_at
FROM my_products;

-- 同一份 HAR 重复导入不应重复计数
DELETE FROM api_calls
WHERE id NOT IN (SELECT MIN(id) FROM api_calls GROUP BY ts, path, method);
CREATE UNIQUE INDEX IF NOT EXISTS uq_api_calls ON api_calls(ts, path, method);
"""

TABLES = {
    "source_goods": "goods_id",
    "suppliers": "supplier_appid",
    "my_products": "product_id",
    "rank_items": None,        # 复合主键，单独处理
    "price_compare": None,
}


def connect(db_path: str | Path) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def _upsert(conn: sqlite3.Connection, table: str, pk: str, rows: list[dict]) -> int:
    if not rows:
        return 0
    cols = list(rows[0].keys())
    placeholders = ",".join("?" * len(cols))
    updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != pk)
    sql = (
        f"INSERT INTO {table} ({','.join(cols)}) VALUES ({placeholders}) "
        f"ON CONFLICT({pk}) DO UPDATE SET {updates}"
    )
    conn.executemany(sql, [tuple(r[c] for c in cols) for r in rows])
    return len(rows)


def _upsert_composite(conn: sqlite3.Connection, table: str, pks: str, rows: list[dict]) -> int:
    if not rows:
        return 0
    cols = list(rows[0].keys())
    placeholders = ",".join("?" * len(cols))
    updates = ",".join(f"{c}=excluded.{c}" for c in cols if c not in pks.split(","))
    sql = (
        f"INSERT INTO {table} ({','.join(cols)}) VALUES ({placeholders}) "
        f"ON CONFLICT({pks}) DO " + (f"UPDATE SET {updates}" if updates else "NOTHING")
    )
    conn.executemany(sql, [tuple(r[c] for c in cols) for r in rows])
    return len(rows)


def save_goods(conn, rows):
    return _upsert(conn, "source_goods", "goods_id", rows)


def save_suppliers(conn, rows):
    return _upsert(conn, "suppliers", "supplier_appid", rows)


def save_products(conn, rows):
    return _upsert(conn, "my_products", "product_id", rows)


def save_api_calls(conn, rows):
    if not rows:
        return 0
    cols = list(rows[0].keys())
    conn.executemany(
        f"INSERT OR IGNORE INTO api_calls ({','.join(cols)}) "
        f"VALUES ({','.join('?' * len(cols))})",
        [tuple(r[c] for c in cols) for r in rows],
    )
    return len(rows)


def save_ranks(conn, rows):
    return _upsert_composite(conn, "rank_items", "rank_key,period,ds,product_id", rows)


def save_compare(conn, rows):
    return _upsert_composite(conn, "price_compare", "base_product_id,similar_product_id", rows)


def log_import(conn, rec: dict) -> None:
    cols = list(rec.keys())
    conn.execute(
        f"INSERT INTO import_log ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
        tuple(rec[c] for c in cols),
    )


def query(conn, sql: str, params: tuple = ()) -> list[dict]:
    cur = conn.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]

def save_econ(conn, rows):
    return _upsert(conn, "goods_econ", "goods_id", rows)
