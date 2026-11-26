"""命令行入口。

  python -m xiaodian har <file.har>    导入 HAR
  python -m xiaodian report            生成 Excel 报表
  python -m xiaodian sql "<SQL>"       直接查询
  python -m xiaodian init              初始化数据库
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

from . import config, db, metrics, report, screening
from .sources import csvfile
from .sources.har import HarImporter


def _utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def cmd_init(args, cfg):
    conn = db.connect(cfg["paths"]["db"])
    db.init_schema(conn)
    print(f"数据库已初始化: {cfg['paths']['db']}")


def cmd_har(args, cfg):
    conn = db.connect(cfg["paths"]["db"])
    db.init_schema(conn)

    imp = HarImporter(args.file).run()
    now = datetime.now().isoformat(timespec="seconds")
    for store in (imp.goods, imp.suppliers, imp.products):
        for rec in store.values():
            if hasattr(rec, "seen_at"):
                rec.seen_at = now

    n_calls = db.save_api_calls(conn, [c.dict() for c in imp.calls])
    n_goods = db.save_goods(conn, [g.dict() for g in imp.goods.values()])
    n_sup = db.save_suppliers(conn, [s.dict() for s in imp.suppliers.values()])
    n_prod = db.save_products(conn, [p.dict() for p in imp.products.values()])
    n_rank = db.save_ranks(conn, [r.dict() for r in imp.ranks.values()])
    n_cmp = db.save_compare(conn, [c.dict() for c in imp.compares.values()])
    n_econ = db.save_econ(conn, [e.dict() for e in imp.econ.values()])
    db.log_import(conn, {
        "file_name": args.file.split("\\")[-1].split("/")[-1],
        "imported_at": now,
        "entries": imp.entries,
        "calls": n_calls,
        "goods": n_goods,
        "suppliers": n_sup,
        "products": n_prod,
        "ranks": n_rank,
    })
    conn.commit()

    s = imp.summary()
    print("HAR 导入完成")
    print(f"  请求条目 {s['entries']:>6}  其中小店接口 {s['calls']}")
    print(f"  货源     {s['goods']:>6}  供应商 {s['suppliers']}  我的商品 {s['products']}")
    print(f"  热榜     {s['ranks']:>6}  同款比价 {s['compares']}  经济数据 {s['econ']}")
    print(f"  数据库   {cfg['paths']['db']}")


def cmd_report(args, cfg):
    conn = db.connect(cfg["paths"]["db"])
    db.init_schema(conn)
    dfs = metrics.load(conn)

    goods = metrics.mark_opportunity(
        metrics.decorate_goods(dfs["source_goods"]), cfg.get("selection", {}))
    sups = metrics.decorate_suppliers(dfs["suppliers"])
    prods = metrics.products_margin(dfs["my_products"], cfg.get("pricing", {}))
    audit = metrics.api_audit(dfs["api_calls"], top=40)

    ranks = dfs["rank_items"].copy()
    if not ranks.empty:
        ranks["佣金率"] = (ranks["commission_ratio_raw"] / 10000).round(4)
        ranks["增长率"] = (ranks["growth_rate_raw"] / 10000).round(4)
        ranks["价格区间(元)"] = (
            (ranks["price_min_fen"] / 100).round(2).astype(str) + " ~ "
            + (ranks["price_max_fen"] / 100).round(2).astype(str))

    out = {
        "_overview": metrics.overall(dfs),
        "goods": goods, "suppliers": sups, "products": prods,
        "ranks": ranks, "compares": dfs["price_compare"],
        "audit": audit, "import_log": dfs["import_log"],
}
    text = report.console_summary(out)
    print(text)
    path = report.write_excel(out, cfg["paths"]["out"])
    txt = Path(cfg["paths"]["out"]) / "summary.txt"
    txt.write_text(text, encoding="utf-8")
    print()
    print(f"报表已生成: {path}")
    print(f"文本摘要:   {txt}")


def cmd_csv(args, cfg):
    """导入手工维护的 CSV（商品表或货源表）。"""
    conn = db.connect(cfg["paths"]["db"])
    db.init_schema(conn)
    head = Path(args.file).open("r", encoding="utf-8-sig").readline().strip()
    if "product_id" in head:
        rows = csvfile.read_products(args.file)
        n = db.save_products(conn, rows)
        conn.commit()
        print(f"商品表导入 {n} 条 -> my_products")
    elif "goods_id" in head:
        rows = csvfile.read_goods(args.file)
        n = db.save_goods(conn, rows)
        conn.commit()
        print(f"货源表导入 {n} 条 -> source_goods")
    else:
        print("表头不识别：需要 product_id（商品表）或 goods_id（货源表）")
        print("可用表头：", ",".join(csvfile.PRODUCT_FIELDS))
        return
    print(f"数据库: {cfg['paths']['db']}")


def cmd_template(args, cfg):
    path = Path(cfg["paths"]["raw"]) / "my_products_template.csv"
    csvfile.write_template(path, products=True)
    print(f"模板已生成: {path}")
    print("用 Excel 打开填写，金额填「元」，product_id 留着不要改。")
    print("填完执行: python -m xiaodian csv \"" + str(path) + "\"")


def cmd_screen(args, cfg):
    conn = db.connect(cfg["paths"]["db"])
    db.init_schema(conn)
    df = screening.build(conn, cfg)
    if df.empty:
        print("货源库为空，请先执行: python -m xiaodian har <file>")
        return
    print("选品因子打分（满分 100，权重：加价30/供应商25/服务15/稀缺15/库存15）")
    print(screening.summary(df))
    cols = ["goods_name", "最低价", "成本", "保底零售", "加价倍数",
            "同款数", "7日销量", "综合分", "判定"]
    cols = [c for c in cols if c in df.columns]
    top = df[cols].head(args.top).rename(columns={"goods_name": "商品名"})
    print()
    print(top.to_string(index=False))
    path = Path(cfg["paths"]["out"]) / f"screen_{datetime.now():%Y%m%d_%H%M}.xlsx"
    df[cols].to_excel(path, index=False)
    print()
    print(f"候选清单: {path}")


def cmd_sql(args, cfg):
    conn = db.connect(cfg["paths"]["db"])
    db.init_schema(conn)
    try:
        rows = db.query(conn, args.query)
    except Exception as e:  # noqa: BLE001 - 给使用者可读提示
        print(f"SQL 执行失败: {e}")
        print("提示: 查元/分转换后的数据用视图 v_goods / v_suppliers / v_products")
        return
    if not rows:
        print("(无结果)")
        return
    print(json.dumps(rows, ensure_ascii=False, indent=2, default=str))


def main(argv=None) -> int:
    _utf8()
    p = argparse.ArgumentParser(prog="xiaodian", description="煦禾好物 · 小店数据中台")
    p.add_argument("--config", default=None)
    sub = p.add_subparsers(dest="cmd", required=True)

    ph = sub.add_parser("har", help="导入 HAR 文件")
    ph.add_argument("file")
    ph.set_defaults(func=cmd_har)

    pr = sub.add_parser("report", help="生成报表")
    pr.set_defaults(func=cmd_report)

    ps = sub.add_parser("sql", help="执行 SQL")
    ps.add_argument("query")
    ps.set_defaults(func=cmd_sql)

    pi = sub.add_parser("init", help="初始化数据库")
    pi.set_defaults(func=cmd_init)

    psc = sub.add_parser("screen", help="选品因子打分")
    psc.add_argument("--top", type=int, default=20)
    psc.set_defaults(func=cmd_screen)

    pcv = sub.add_parser("csv", help="导入手工维护的 CSV")
    pcv.add_argument("file")
    pcv.set_defaults(func=cmd_csv)

    ptp = sub.add_parser("template", help="生成商品 CSV 模板")
    ptp.set_defaults(func=cmd_template)

    args = p.parse_args(argv)
    cfg = config.load(args.config)
    args.func(args, cfg)
    return 0

