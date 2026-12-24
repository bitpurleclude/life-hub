# -*- coding: utf-8 -*-
"""记账演示数据生成：全部编造（商户名一律带“示例”，绝不含真实数字/姓名/地名）。"""
from __future__ import annotations

import calendar
import json
import random
from datetime import date

from lifehub.core.finance import round_fen
from lifehub.ledger import Ledger, PLATFORM_LABELS, _blank_panorama_year, _finalize_panorama, migrate_ledger_schema

DEMO_START, DEMO_END = date(2026, 5, 1), date(2026, 12, 8)
DEMO_SALARY = 12345.0
DEMO_OPENING_BALANCE = 10000.0
CATEGORY_SEED = [
    ("餐饮美食", "expense", "一日三餐、外卖、饮品"), ("交通出行", "expense", "地铁、打车、加油、停车"),
    ("商超日用", "expense", "超市、便利店、日用"), ("居家物业", "expense", "物业、水电、宽带"),
    ("医疗健康", "expense", "药房、诊所、医院"), ("数码电器", "expense", "数码、家电、订阅"),
    ("服饰美容", "expense", "服装、理发、护肤"), ("娱乐休闲", "expense", "电影、运动、演出"),
    ("通讯网络", "expense", "话费、流量、会员"), ("爱车养车", "expense", "洗车、保养、维修、车险、停车"),
    ("其他支出", "expense", "没有归入以上类目的支出"),
    ("工资收入", "income", "工资、奖金"), ("其他收入", "income", "退款之外的零星收入"),
    ("划转还款", "transfer", "还款、账户间划转，不计收支"),
]
MERCHANTS = [  # (类目, 平台, 对方, 最低, 最高)
    ("餐饮美食", "alipay", "示例食堂", 12, 38), ("餐饮美食", "meituan", "示例餐馆", 22, 68),
    ("餐饮美食", "wechat", "示例面馆", 10, 30), ("交通出行", "alipay", "示例地铁", 3, 12),
    ("交通出行", "alipay", "示例打车", 12, 45), ("交通出行", "bank", "示例加油站", 200, 420),
    ("商超日用", "wechat", "示例超市", 20, 160), ("商超日用", "alipay", "示例便利店", 8, 60),
    ("居家物业", "bank", "示例物业电费", 80, 260), ("医疗健康", "alipay", "示例药房", 25, 180),
    ("医疗健康", "bank", "示例诊所", 150, 600), ("数码电器", "jd", "示例数码旗舰店", 99, 1899),
    ("服饰美容", "jd", "示例服饰店", 79, 499), ("服饰美容", "wechat", "示例理发店", 25, 88),
    ("娱乐休闲", "alipay", "示例影院", 30, 120), ("娱乐休闲", "wechat", "示例游泳馆", 20, 60),
    ("通讯网络", "alipay", "示例电信", 30, 120), ("通讯网络", "bank", "示例宽带", 60, 200),
    ("其他支出", "jd", "示例杂货铺", 15, 200),
]
PER_MONTH = {"alipay": 42, "wechat": 26, "jd": 10, "meituan": 16, "bank": 5}
DEMO_RULES = [
    ("any", "counterparty", "示例食堂", "餐饮美食", 90, 1), ("any", "counterparty", "示例餐馆", "餐饮美食", 90, 1),
    ("any", "counterparty", "示例面馆", "餐饮美食", 90, 1), ("any", "counterparty", "示例地铁", "交通出行", 90, 1),
    ("any", "counterparty", "示例打车", "交通出行", 90, 1), ("any", "counterparty", "示例加油站", "交通出行", 90, 1),
    ("any", "counterparty", "示例超市", "商超日用", 90, 1), ("any", "counterparty", "示例物业电费", "居家物业", 90, 1),
    ("any", "counterparty", "示例药房", "医疗健康", 90, 1), ("jd", "counterparty", "示例数码旗舰店", "数码电器", 90, 1),
    ("bank", "counterparty", "示例公司", "工资收入", 10, 1), ("bank", "summary", "示例花呗", "划转还款", 20, 1),
]


def seed_demo(ledger: Ledger) -> Ledger:
    """造 2026-05 到 2026-12-08 的编造流水。"""
    rng = random.Random(20261209)
    conn = ledger.conn
    for i, (name, kind, note) in enumerate(CATEGORY_SEED):
        conn.execute("INSERT INTO categories(name, kind, star, display_order, note) VALUES(?,?,?,?,?)", (name, kind, 0, i, note))
    for platform, scope, pattern, category, prio, builtin in DEMO_RULES:
        conn.execute("INSERT INTO rules(platform, scope, pattern, category, note, priority, builtin) VALUES(?,?,?,?,?,?,?)",
                     (platform, scope, pattern, category, "演示规则", prio, builtin))
    rows: list[dict] = []

    def tx(day, hhmm, platform, amount, category, summary, cp, item, direction, classify="builtin:平台分类", **extra):
        rows.append({"tx_time": f"{day} {hhmm}:00", "platform": platform, "amount": round(amount, 2), "summary": summary,
                     "counterparty": cp, "item": item, "direction": direction, "category_auto": category,
                     "classify_by": classify, "source": "import", "import_id": 1, "flags": {}, **extra})

    months = []
    y, m = DEMO_START.year, DEMO_START.month
    while (y, m) <= (DEMO_END.year, DEMO_END.month):
        months.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    pending_left = 8
    for (y, m) in reversed(months):
        last_day = min(calendar.monthrange(y, m)[1], DEMO_END.day) if (y, m) == (DEMO_END.year, DEMO_END.month) else calendar.monthrange(y, m)[1]
        tx(f"{y}-{m:02d}-10", "09:30", "bank", DEMO_SALARY, "工资收入", "工资", "示例公司", "当月工资", "income", "rule#11:示例公司")
        if m % 3 == 0:
            tx(f"{y}-{m:02d}-15", "14:00", "bank", 234.5, "其他收入", "转账", "示例平台", "活动返现", "income")
        repay = round(rng.uniform(800, 1800), 2)
        tx(f"{y}-{m:02d}-09", "10:00", "bank", -repay, "划转还款", "示例花呗-还款", "示例花呗", "账单还款", "transfer", "rule#12:示例花呗")
        tx(f"{y}-{m:02d}-09", "10:00", "alipay", repay, "划转还款", "不计收支", "示例花呗", "花呗还款", "transfer")
        refund_day = rng.randint(5, 20)
        tx(f"{y}-{m:02d}-{refund_day:02d}", "20:30", "jd", -299.0, "数码电器", "消费", "示例数码旗舰店", "示例配件", "expense")
        tx(f"{y}-{m:02d}-{min(last_day, refund_day + 3):02d}", "11:00", "jd", 299.0, "数码电器", "退款", "示例数码旗舰店", "示例配件退款", "net0")
        for platform, count in PER_MONTH.items():
            pool = [x for x in MERCHANTS if x[1] == platform]
            for _ in range(count):
                day = rng.randint(1, last_day)
                category, _, cp, lo, hi = rng.choice(pool)
                amount = round(rng.uniform(lo, hi), 2)
                hhmm = f"{rng.choice([8, 12, 13, 18, 19, 20, 21]):02d}:{rng.randint(0, 59):02d}"
                make_pending = pending_left > 0 and (y, m) >= (DEMO_END.year, DEMO_END.month - 1) and rng.random() < 0.12
                if make_pending:
                    pending_left -= 1
                    tx(f"{y}-{m:02d}-{day:02d}", hhmm, platform, -amount, "其他支出", "其他", "示例商户", "待归类消费", "expense",
                       "fallback:无规则命中", flags={"pending": 1})
                else:
                    tx(f"{y}-{m:02d}-{day:02d}", hhmm, platform, -amount, category, category, cp, f"{cp}消费", "expense",
                       f"rule#N:{cp}" if rng.random() < 0.6 else "builtin:平台分类")
    rows.sort(key=lambda r: r["tx_time"])
    # 补充固定虚构现用车相关流水（洗车/保养/维修/停车/车险/高速ETC/用品配件/待复核），不改动随机序列
    sample_vehicle_rows = [
        ("2026-06-12", "10:15", "alipay", -38.0, "交通出行", "洗车", "示例洗车店", "精洗车身与内饰吸尘", "expense"),
        ("2026-07-08", "14:20", "wechat", -320.0, "其他支出", "保养", "示例养车工坊", "常规小保养机油机滤更换", "expense"),
        ("2026-07-26", "18:45", "alipay", -15.0, "交通出行", "停车费", "示例购物中心停车场", "临时停车缴费", "expense"),
        ("2026-08-19", "09:10", "alipay", -3860.0, "其他支出", "车险续保", "示例车险渠道", "交强险+商业车险年度保单", "expense"),
        ("2026-09-05", "16:30", "wechat", -80.0, "其他支出", "补胎", "示例汽修厂", "右后轮扎钉补胎与动平衡", "expense"),
        ("2026-09-28", "20:05", "alipay", -64.5, "交通出行", "通行费", "示例高速ETC", "高速通行费自动扣费", "expense"),
        ("2026-10-14", "11:40", "jd", -89.0, "商超日用", "汽车用品", "示例汽车用品旗舰店", "四季防冻玻璃水与硅胶雨刮片", "expense"),
        ("2026-11-02", "15:12", "wechat", -45.0, "交通出行", "洗车", "示例自助洗车点", "自助洗车充值与精洗", "expense"),
        ("2026-11-18", "17:50", "alipay", -20.0, "交通出行", "停车费", "示例景区停车场", "周末出游临时停车费", "expense"),
        ("2026-12-01", "12:18", "wechat", -120.0, "爱车养车", "汽车服务", "示例汽车服务中心", "门店扫码付款", "expense"),
    ]
    for day_s, hhmm_s, plat_s, amt_s, cat_s, sum_s, cp_s, item_s, dir_s in sample_vehicle_rows:
        rows.append({
            "tx_time": f"{day_s} {hhmm_s}:00",
            "platform": plat_s,
            "amount": round(amt_s, 2),
            "summary": sum_s,
            "counterparty": cp_s,
            "item": item_s,
            "direction": dir_s,
            "category_auto": cat_s,
            "classify_by": "builtin:平台分类",
            "source": "import",
            "import_id": 1,
            "flags": {},
        })
    rows.sort(key=lambda r: r["tx_time"])
    balance = DEMO_OPENING_BALANCE
    refund_pairs: list[tuple[int, int]] = []
    repay_pairs: list[tuple[int, int]] = []
    alipay_repay_ids: dict[str, int] = {}
    expense_ids: dict[str, int] = {}
    with ledger.lock:
        for n, r in enumerate(rows, 1):
            if r["platform"] == "bank":
                balance = round(balance + r["amount"], 2)
            cur = conn.execute(
                "INSERT INTO transactions(platform, dedup_key, tx_time, amount, summary, counterparty, item, pay_method, status, "
                "balance, source, import_id, search_text, direction, category_auto, classify_by, flags) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (r["platform"], f"demo-{n}", r["tx_time"], r["amount"], r["summary"], r["counterparty"], r["item"],
                 {"bank": "储蓄卡", "alipay": "余额宝", "jd": "白条", "meituan": "月付", "wechat": "零钱"}[r["platform"]],
                 "交易成功", balance if r["platform"] == "bank" else None, "import", 1,
                 " ".join([r["summary"], r["counterparty"], r["item"]]), r["direction"], r["category_auto"], r["classify_by"],
                 json.dumps(r["flags"], ensure_ascii=False)))
            tid = cur.lastrowid
            if r["platform"] == "alipay" and r["direction"] == "transfer":
                alipay_repay_ids[r["tx_time"][:7]] = tid
            elif r["platform"] == "bank" and r["direction"] == "transfer":
                repay_pairs.append(tid)
            elif r["direction"] == "expense" and r["platform"] == "jd":
                expense_ids[r["tx_time"][:7]] = tid
            elif r["direction"] == "net0":
                refund_pairs.append(tid)
        for bank_id in repay_pairs:
            month = conn.execute("SELECT substr(tx_time,1,7) AS m FROM transactions WHERE id=?", (bank_id,)).fetchone()["m"]
            if month in alipay_repay_ids:
                conn.execute("INSERT INTO tx_links(parent_id, child_id, kind) VALUES(?,?,?)", (alipay_repay_ids[month], bank_id, "repay_of"))
        for refund_id in refund_pairs:
            month = conn.execute("SELECT substr(tx_time,1,7) AS m FROM transactions WHERE id=?", (refund_id,)).fetchone()["m"]
            if month in expense_ids:
                conn.execute("INSERT INTO tx_links(parent_id, child_id, kind) VALUES(?,?,?)", (expense_ids[month], refund_id, "refund_of"))
        for i, (y, m) in enumerate(reversed(months), 1):
            conn.execute("INSERT INTO imports(ts, platform, orig_name, stored_path, sha256, date_from, date_to, rows_total, rows_new, rows_dup, status, message) "
                         "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                         (f"{y}-{m:02d}-01 12:00:00", "alipay", f"示例账单_{y}{m:02d}.zip", f"(演示)/alipay/{y}{m:02d}.zip",
                          f"demo{i:060d}", f"{y}-{m:02d}-01", f"{y}-{m:02d}-28", 120, 116, 4, "ok", "导入 116 笔，跳过 4 行"))
        ledger.inbox = [{"name": "示例账单_本期.zip", "size_bytes": 48_640, "platform": "alipay", "status": "ready"},
                        {"name": "示例银行流水.pdf", "size_bytes": 182_044, "platform": "bank", "status": "ready"}]
        ledger.files = [{"name": "统一收支报表_演示_20261201.xlsx", "size_bytes": 194_560, "kind": "excel", "demo": True}]
        migrate_ledger_schema(conn)
        conn.commit()
    # 补充 100% 虚构的演示旅行行程（挂载若干虚构交易，支持体验旅行账本与剔除旅行口径）
    _seed_demo_trips(ledger)
    ledger.demo_recon(ts=f"{DEMO_END} 12:05:00")
    return ledger


def _seed_demo_trips(ledger: Ledger) -> None:
    from lifehub.ledger_trips import add_trip_items, create_trip

    fixed_ts = f"{DEMO_END}T12:00:00"
    trip1 = create_trip(
        ledger,
        name="示例周末自驾",
        destination="示例海滨",
        start_date="2026-10-02",
        end_date="2026-10-04",
        budget_yuan=2000.0,
        companions=2,
        status="settled",
        note="演示行程：周末短途自驾",
        now_ts=fixed_ts,
    )
    trip2 = create_trip(
        ledger,
        name="示例跨年短途游",
        destination="示例山城",
        start_date="2026-12-26",
        end_date="2026-12-28",
        budget_yuan=3000.0,
        companions=3,
        status="planning",
        note="演示行程：筹备中",
        now_ts=fixed_ts,
    )
    oct_rows = ledger.q(
        "SELECT id FROM transactions WHERE direction='expense' AND tx_time >= '2026-10-01' AND tx_time <= '2026-10-05' ORDER BY tx_time LIMIT 4"
    )
    if oct_rows:
        add_trip_items(ledger, int(trip1["id"]), [int(r["id"]) for r in oct_rows], source="auto_candidate", now_ts=fixed_ts)
    dec_rows = ledger.q(
        "SELECT id FROM transactions WHERE direction='expense' AND tx_time >= '2026-12-01' AND tx_time <= '2026-12-08' ORDER BY amount ASC LIMIT 2"
    )
    if dec_rows:
        add_trip_items(ledger, int(trip2["id"]), [int(r["id"]) for r in dec_rows], source="manual", now_ts=fixed_ts)


# ================================================================ 多年全景演示预览
_PANORAMA_DEMO_BASE = {
    2019: 16800, 2020: 19400, 2021: 22300, 2022: 25900,
    2023: 30400, 2024: 28600, 2025: 34200, 2026: 23800,
}
_PANORAMA_DEMO_SEASON = [0.94, 1.22, 0.83, 0.90, 1.00, 1.08, 1.06, 1.16, 0.92, 1.04, 1.30, 1.12]
_PANORAMA_DEMO_SHOPS = [
    ("示例外卖", "午饭", "餐饮美食", "meituan"),
    ("示例咖啡馆", "拿铁", "餐饮美食", "alipay"),
    ("示例生鲜超市", "水果与牛奶", "商超日用", "alipay"),
    ("示例加油站", "加油", "交通出行", "alipay"),
    ("示例网约车", "网约车", "交通出行", "alipay"),
    ("示例综合电商", "抽纸与洗衣液", "商超日用", "jd"),
    ("示例生鲜电商", "牛腩与虾仁", "商超日用", "jd"),
    ("示例游戏平台", "游戏", "娱乐休闲", "alipay"),
    ("示例电信", "话费充值", "通讯网络", "alipay"),
    ("示例口腔诊所", "洗牙", "医疗健康", "alipay"),
    ("示例快递", "寄件", "其他支出", "alipay"),
    ("示例理发店", "剪发", "服饰美容", "meituan"),
    ("示例餐馆", "火锅", "餐饮美食", "meituan"),
    ("示例团购百货", "收纳盒与纸巾", "商超日用", "bank"),
    ("示例打印店", "打印", "其他支出", "alipay"),
    ("示例游泳馆", "游泳", "娱乐休闲", "meituan"),
    ("示例云订阅", "月费订阅", "数码电器", "alipay"),
    ("示例地铁", "地铁", "交通出行", "alipay"),
]


def _demo_panorama_year(year: int, *, with_txs: bool = False) -> dict:
    """按固定随机种子生成某一年的虚构全景数据，用于体验多年数轴滚动与交互。"""
    rnd = random.Random(f"panorama-{year}")
    last_month = 11 if year == 2026 else 12
    weights = _PANORAMA_DEMO_SEASON[:last_month]
    total_w = sum(weights)
    year_obj = _blank_panorama_year(year)
    salary = float(12000 + (year - 2019) * 800)

    for m in range(1, last_month + 1):
        target = _PANORAMA_DEMO_BASE[year] * weights[m - 1] / total_w * rnd.uniform(0.88, 1.12)
        dim = calendar.monthrange(year, m)[1]
        day_weights = [
            1.35 if date(year, m, d).weekday() >= 4 else (1.08 if date(year, m, d).weekday() == 2 else 1.0)
            for d in range(1, dim + 1)
        ]
        n = rnd.randint(16, 30)
        pairs = []
        for _ in range(n):
            d = rnd.choices(range(1, dim + 1), weights=day_weights, k=1)[0]
            pairs.append([d, rnd.lognormvariate(3.0, 1.05), rnd.choice(_PANORAMA_DEMO_SHOPS), rnd.randint(7, 22), rnd.randint(0, 59)])

        scale = target / sum(p[1] for p in pairs)
        for p in pairs:
            p[1] = round(p[1] * scale, 2)
        pairs.sort(key=lambda p: p[1], reverse=True)
        pairs[0][1] = round(pairs[0][1] + target - sum(p[1] for p in pairs), 2)

        mo = year_obj["months"][m - 1]
        sal_day = mo["days"].setdefault("10", {"expense_yuan": 0.0, "income_yuan": 0.0, "tx_count": 0, **({"txs": []} if with_txs else {})})
        sal_day["income_yuan"] += salary
        sal_day["tx_count"] += 1
        if with_txs:
            dstr = f"{year}-{m:02d}-10"
            sal_day["txs"].append({
                "id": 0,
                "platform": "bank",
                "platform_label": PLATFORM_LABELS["bank"],
                "tx_time": f"{dstr} 09:30:00",
                "date": dstr,
                "time": "09:30",
                "amount_yuan": salary,
                "direction": "income",
                "summary": "工资",
                "counterparty": "示例公司",
                "item": "当月工资（多年演示）",
                "pay_method": "储蓄卡",
                "order_no": "",
                "balance_yuan": None,
                "category": "工资收入",
                "category_auto": "工资收入",
                "category_user": None,
                "note": "多年全景演示虚构数据",
                "classify_by": "demo:panorama",
                "status": "confirmed",
                "manually_confirmed": False,
                "duplicate_of": None,
                "source": "demo_panorama",
                "links": [],
            })

        for d, amt, shop, hh, mm in pairs:
            if amt <= 0:
                continue
            day_obj = mo["days"].setdefault(
                str(d),
                {"expense_yuan": 0.0, "income_yuan": 0.0, "tx_count": 0, **({"txs": []} if with_txs else {})},
            )
            day_obj["expense_yuan"] += amt
            day_obj["tx_count"] += 1
            if with_txs:
                dstr = f"{year}-{m:02d}-{d:02d}"
                hhmm = f"{hh:02d}:{mm:02d}"
                plat = shop[3]
                day_obj["txs"].append({
                    "id": 0,
                    "platform": plat,
                    "platform_label": PLATFORM_LABELS.get(plat, plat),
                    "tx_time": f"{dstr} {hhmm}:00",
                    "date": dstr,
                    "time": hhmm,
                    "amount_yuan": -amt,
                    "direction": "expense",
                    "summary": shop[1],
                    "counterparty": shop[0],
                    "item": shop[1],
                    "pay_method": {"bank": "储蓄卡", "alipay": "余额宝", "jd": "白条", "meituan": "月付", "wechat": "零钱"}.get(plat, ""),
                    "order_no": "",
                    "balance_yuan": None,
                    "category": shop[2],
                    "category_auto": shop[2],
                    "category_user": None,
                    "note": "",
                    "classify_by": "demo:panorama",
                    "status": "confirmed",
                    "manually_confirmed": False,
                    "duplicate_of": None,
                    "source": "demo_panorama",
                    "links": [],
                })

        mo["expense_yuan"] = sum(v["expense_yuan"] for v in mo["days"].values())
        mo["income_yuan"] = sum(v["income_yuan"] for v in mo["days"].values())
        mo["tx_count"] = sum(v["tx_count"] for v in mo["days"].values())

    return year_obj


def build_demo_panorama() -> dict:
    years = [_demo_panorama_year(y, with_txs=False) for y in sorted(_PANORAMA_DEMO_BASE)]
    return _finalize_panorama("demo", years)


def demo_panorama_day(day_str: str) -> dict:
    try:
        y, m, d = (int(x) for x in day_str.split("-"))
    except (TypeError, ValueError):
        return {"date": day_str, "expense_yuan": 0.0, "income_yuan": 0.0, "tx_count": 0, "items": []}
    if y not in _PANORAMA_DEMO_BASE or not 1 <= m <= 12:
        return {"date": day_str, "expense_yuan": 0.0, "income_yuan": 0.0, "tx_count": 0, "items": []}
    yr = _demo_panorama_year(y, with_txs=True)
    day_obj = yr["months"][m - 1]["days"].get(str(d))
    if not day_obj:
        return {"date": day_str, "expense_yuan": 0.0, "income_yuan": 0.0, "tx_count": 0, "items": []}
    txs = sorted(day_obj["txs"], key=lambda t: t["time"])
    return {
        "date": day_str,
        "expense_yuan": round_fen(sum(-t["amount_yuan"] for t in txs if t["direction"] == "expense")),
        "income_yuan": round_fen(sum(t["amount_yuan"] for t in txs if t["direction"] == "income")),
        "tx_count": len(txs),
        "items": txs,
    }
