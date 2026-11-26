"""报表输出：Excel 多 sheet + 控制台摘要。"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd

COLUMN_CN = {
    "goods_id": "货源ID",
    "goods_name": "商品名",
    "min_price_yuan": "最低价(元)",
    "max_price_yuan": "最高价(元)",
    "sales_count": "销量",
    "stock_count": "库存",
    "supplier_appid": "供应商ID",
    "seven_day_return": "七天无理由",
    "freight_insurance": "运费险",
    "pay_after_use": "先用后付",
    "机会分": "机会分",
}


def _cn(df: pd.DataFrame) -> pd.DataFrame:
    return df.rename(columns={k: v for k, v in COLUMN_CN.items() if k in df.columns})


def write_excel(dfs: dict[str, pd.DataFrame], out_dir: str | Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"report_{datetime.now():%Y%m%d_%H%M}.xlsx"

    overview = pd.DataFrame(
        [{"指标": k, "数值": v} for k, v in dfs.get("_overview", {}).items()]
    )
    sheets = {
        "概览": overview,
        "供应商": dfs.get("suppliers", pd.DataFrame()),
        "货源库": _cn(dfs.get("goods", pd.DataFrame())),
        "我的商品": dfs.get("products", pd.DataFrame()),
        "热榜": dfs.get("ranks", pd.DataFrame()),
        "同款比价": dfs.get("compares", pd.DataFrame()),
        "接口审计": dfs.get("audit", pd.DataFrame()),
        "导入日志": dfs.get("import_log", pd.DataFrame()),
    }

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, df in sheets.items():
            if df is None or df.empty:
                df = pd.DataFrame({"(空)": []})
            df.to_excel(writer, sheet_name=name, index=False)
            ws = writer.sheets[name]
            for i, col in enumerate(df.columns, start=1):
                width = max(10, min(52, int(max([len(str(col)) * 2 + 4] + [
                    len(str(v)) for v in df[col].head(200)
                ]))))
                ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = width
            ws.freeze_panes = "A2"
    return path


def console_summary(dfs: dict[str, pd.DataFrame]) -> str:
    lines = []
    ov = dfs.get("_overview", {})
    lines.append("=" * 56)
    lines.append(" 煦禾好物 · 数据概览")
    lines.append("=" * 56)
    for k, v in ov.items():
        lines.append(f" {k:<14}{v}")

    sup = dfs.get("suppliers", pd.DataFrame())
    if not sup.empty:
        lines.append("")
        lines.append("-- 供应商 TOP5（按选品评分）--")
        cols = ["supplier_name", "综合分", "准时发货率", "售后分", "online_goods_count"]
        cols = [c for c in cols if c in sup.columns]
        for _, r in sup.sort_values("选品评分", ascending=False).head(5).iterrows():
            lines.append("  %-22s 综合 %s | 准时 %s | 售后 %s | 在架 %s" % (
                str(r.get("supplier_name", ""))[:20],
                r.get("综合分", "-"),
                f"{r.get('准时发货率', 0):.0%}",
                r.get("售后分", "-"),
                r.get("online_goods_count", "-"),
            ))

    goods = dfs.get("goods", pd.DataFrame())
    if not goods.empty:
        lines.append("")
        lines.append("-- 货源 TOP5（按机会分）--")
        for _, r in goods.head(5).iterrows():
            lines.append("  %-28s %6.2f 元 | 销量 %-6s | 机会分 %s" % (
                str(r.get("goods_name", ""))[:26],
                r.get("min_price_yuan", 0),
                r.get("sales_count", 0),
                r.get("机会分", 0),
            ))

    prod = dfs.get("products", pd.DataFrame())
    if not prod.empty:
        lines.append("")
        lines.append("-- 我的商品 --")
        for _, r in prod.iterrows():
            lines.append("  %-26s 售价 %s | 成本 %s | 单件利润 %s (%s)" % (
                str(r.get("title", ""))[:24],
                r.get("售价", "-"), r.get("成本", "-"),
                r.get("单件利润", "-"),
                f"{r.get('利润率', 0):.0%}" if pd.notna(r.get("利润率")) else "-",
            ))

    audit = dfs.get("audit", pd.DataFrame())
    if not audit.empty:
        lines.append("")
        lines.append("-- 接口最慢 TOP5 --")
        for _, r in audit.head(5).iterrows():
            lines.append("  %-58s %6d ms × %d" % (
                str(r.get("path", ""))[:56], r.get("平均耗时ms", 0), r.get("调用次数", 0)))
    return "\n".join(lines)