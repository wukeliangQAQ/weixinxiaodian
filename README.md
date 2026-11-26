# 煦禾好物 · 小店数据中台

微信小店（煦禾好物）的**数据采集 → 入库 → 量化 → 报表**工具集。
Python 3.12 / SQLite / pandas。单机可跑，不依赖任何第三方 SaaS。

## 这个项目解决什么

| 需求 | 模块 | 现状 |
|---|---|---|
| 抓包离线还原（HAR） | `sources/har.py` | ✅ 可用，已在真实 HAR 上验证 |
| 货源库 + 供应商评分 | `db.py` / `metrics.py` | ✅ 可用 |
| 单品毛利与比价 | `metrics.py` | ✅ 可用 |
| 接口调用审计（性能/频率） | `sources/har.py` | ✅ 可用 |
| 官方开放平台 API 对接 | `sources/openapi.py` | 🚧 骨架，需 AppID/Secret |
| CSV 手工导入 | `sources/csvfile.py` | 🚧 骨架 |
| 订单/售后自动同步 | 待接开放平台 | ⏳ 需 API 权限 |

## 合规边界（重要，先读）

这个项目**不做**下面这些事，原因写在后面：

1. **不重放后台 `shop-faas/*` 接口做自动化操作。**
   抓包里的这些接口带登录态 token、`goGFinderSec` 内容安全校验链路和频率风控。
   用脚本重放属于"非正常访问"，轻则接口拒绝，重则判定异常操作、限流封店。
   这些接口只用于**离线解析**——把你自己的操作记录还原成结构化数据。

2. **不做多店铺店群、不做批量搬运上架。**
   平台明确打击批量低质铺货，且你只有一家店，没必要。

3. **HAR 文件含登录态，永不入库、永不提交。**
   `data/raw/*.har` 已在 `.gitignore` 里；解析时只提取业务字段，cookie / token / uin 直接丢弃。

**能自动化的正路只有两条**：官方开放平台 API（`sources/openapi.py`）、官方分销绑定。

## 持续采集的推荐工作流

后台接口不能高频脚本重放（风控），所以持续量化靠「**正常操作 + 定期导出**」：

1. 每周照常逛一次货源市场、看一眼商品列表（你自己的正常行为）
2. Reqable 停止录制 → 导出 HAR
3. `python -m xiaodian har <新文件>.har`
4. `python -m xiaodian report`

同一 `goods_id` / `product_id` 会 upsert 覆盖，多份 HAR 累积后就能做**价格与库存的时间序列**。
下一步可以加 `snapshot_date` 字段做趋势图（见待办）。

## 选品量化

```powershell
python -m xiaodian screen --top 20
```

五个因子（满分 100）：

| 因子 | 权重 | 口径 |
|---|---|---|
| 加价空间 | 30 | 保底零售价 ÷ 成本价，1.5 倍起步、4 倍满分 |
| 供应商质量 | 25 | 综合分×0.4 + 商品分×0.25 + 售后分×0.2 + 物流分×0.15 |
| 服务保障 | 15 | 七天无理由 + 运费险 + 先用后付，各 1/3 |
| 供给稀缺 | 15 | 1 ÷ (1 + 同款数 ÷ 10)，同款越少越高 |
| 库存真实性 | 15 | 按「库存 ÷ 日均销量」算备货天数，7–90 天最健康 |

**前提**：`成本价 / 保底零售价 / 同款数` 只在**货源详情页**的接口里返回。
列表页搜到的商品没有这三个字段，会被标成「缺经济数据」。
所以抓包时要逐个点开候选商品的详情页，否则打分跑不出来。

## 快速开始

```powershell
cd D:\projects\xiaodian

# 1. 导入抓包（自动去重，可反复导入）
python -m xiaodian har "D:\ThinkPad\Desktop\rumt-zh.com_2026_11_26_14_12_47.har"

# 2. 出报表（Excel + 控制台摘要）
python -m xiaodian report

# 3. 直接查库
python -m xiaodian sql "select goods_name, min_price_yuan, supplier_appid from source_goods order by min_price_yuan limit 10"
```

报表输出：`data/out/report_YYYYMMDD_HHMM.xlsx`

## 目录

```
xiaodian/
├─ config.yaml          运行配置（阈值、目录、限速）
├─ .env.example         密钥模板（AppID/Secret 只放这里，别进 git）
├─ xiaodian/
│  ├─ models.py         数据模型（金额统一"分"，评分统一"万分制"）
│  ├─ db.py             SQLite 建表 / upsert / 查询
│  ├─ sources/
│  │  ├─ har.py         HAR 解析：货源、供应商、我的商品、接口审计
│  │  ├─ openapi.py     官方开放平台（骨架）
│  │  └─ csvfile.py     CSV 导入（骨架）
│  ├─ metrics.py        毛利率、比价、供应商综合分、商品健康度
│  ├─ report.py         Excel 多 sheet + 控制台摘要
│  └─ cli.py            命令行入口
├─ data/
│  ├─ raw/              原始文件（HAR / CSV），不入库
│  ├─ db/shop.db        SQLite 主库
│  └─ out/              报表输出
├─ tests/
└─ scripts/
```

## 数据口径

| 项 | 口径 |
|---|---|
| 金额 | 全部存**分**（int），展示时 /100。避免浮点误差 |
| 评分 | 平台返回万分制，存原值，展示 `/10000`（47300 → 4.73） |
| 百分比 | 万分制，10000 = 100% |
| 主键 | 货源 `goods_id`、供应商 `supplier_appid`、我的商品 `product_id` |
| 毛利 | `售价 − 成本 − 平台费(可配) − 预估售后损耗(可配)` |

## 已从 HAR 验证的字段

- 货源：`goodsId / goodsName / minSkuPrice / salesCount / stockCount / supplierAppid / extraService`
- 供应商：`supplierName / supplyScore / subScores / onTimeDeliveryRate / delivery_48hRate / deliveryOrderCount / onlineGoodsCount / partnerShopCount`
- 商品：`productId / title / category / skuList[].productSkuInfo.salePrice / supplierConfig{costPrice, suggestRetailPrice, lowestRetailPrice}`
- 榜单：`rankItem{productName, orderCnt, salePriceMin/Max, commissionRatio, growthRate}`

## 待办（下一批）

- [ ] 订单表：接开放平台拉单（需 AppID/Secret + 订单权限）
- [ ] 售后表：退款率、纠纷率、完结时长
- [ ] 每日快照：商品价格/库存变化追踪（做竞品监控）
- [ ] 定时任务：Windows 计划任务每日 9:00 跑一次