# -*- coding: utf-8 -*-
"""微信支付账单适配器（纯函数）：支持微信导出的 .xlsx 与 .csv，含表头总笔数/收支额 L0 硬核平。"""
from __future__ import annotations

import csv
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timedelta

from lifehub.core.billing.types import BillParseError, CanonicalTx, ParsedBatch, ReconcileResult
from lifehub.core.finance import round_fen

CHANNEL = "wechat"
PARSER_VERSION = "wechat_v1"

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS = {"m": NS_MAIN}

CARD_LAST4_RE = re.compile(r"[（(](\d{4})[)）]")
MONEY_RE = re.compile(r"([+-]?\d[\d,]*(?:\.\d{1,2})?)")
DECLARED_COUNT_RE = re.compile(r"共\s*(\d+)\s*笔记录")
DECLARED_INCOME_RE = re.compile(r"收入\s*[:：]\s*\d+\s*笔\s*([0-9,]+\.\d{1,2})\s*元")
DECLARED_EXPENSE_RE = re.compile(r"支出\s*[:：]\s*\d+\s*笔\s*([0-9,]+\.\d{1,2})\s*元")
RANGE_RE = re.compile(r"起始时间\s*[:：]\s*\[(\d{4}-\d{2}-\d{2})[^\]]*\]\s*终止时间\s*[:：]\s*\[(\d{4}-\d{2}-\d{2})[^\]]*\]")

REFUND_HINTS = ("退款", "退货", "退回", "冲正")
REPAY_HINTS = ("信用卡还款",)
TRANSFER_HINTS = ("零钱充值", "零钱提现", "零钱通", "转入零钱通", "零钱通转出", "理财通")
SKIP_STATUSES = ("交易关闭", "已关闭", "待支付", "支付失败")


def _col_index(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha())
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch.upper()) - ord("A") + 1)
    return max(0, idx - 1)


def read_xlsx_first_sheet_rows(raw_bytes: bytes) -> list[list[str]]:
    """纯标准库读取单个 xlsx 首个工作表所有行（兼容 inlineStr / sharedStrings / 数值日期）。"""
    rows_out: list[list[str]] = []
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        names = set(zf.namelist())
        if "xl/workbook.xml" not in names or "xl/_rels/workbook.xml.rels" not in names:
            raise BillParseError("无效的 XLSX 工作簿", channel=CHANNEL, parser_version=PARSER_VERSION)
        sst: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", NS):
                sst.append("".join(t.text or "" for t in si.iter(f"{{{NS_MAIN}}}t")))
        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_map = {el.attrib["Id"]: el.attrib["Target"].lstrip("/") for el in rels}
        sh = wb.find(".//m:sheet", NS)
        if sh is None:
            return []
        rid = sh.attrib["{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"]
        target = rel_map[rid]
        if not target.startswith("xl/"):
            target = "xl/" + target
        sroot = ET.fromstring(zf.read(target))
        for r in sroot.findall(".//m:sheetData/m:row", NS):
            cells: dict[int, str] = {}
            max_col = -1
            for c in r.findall("m:c", NS):
                col = _col_index(c.attrib.get("r", "A1"))
                max_col = max(max_col, col)
                t = c.attrib.get("t")
                v = c.find("m:v", NS)
                is_el = c.find("m:is", NS)
                if t == "inlineStr" and is_el is not None:
                    val = "".join(x.text or "" for x in is_el.iter(f"{{{NS_MAIN}}}t"))
                elif v is None or v.text is None:
                    val = ""
                elif t == "s":
                    val = sst[int(v.text)]
                else:
                    val = v.text
                cells[col] = val.strip()
            if max_col >= 0:
                rows_out.append([cells.get(i, "") for i in range(max_col + 1)])
    return rows_out


def decode_csv_rows(raw_bytes: bytes) -> list[list[str]]:
    text = ""
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            text = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not text:
        text = raw_bytes.decode("utf-8", errors="replace")
    return [[c.strip().strip("\t") for c in row] for row in csv.reader(io.StringIO(text))]


def is_wechat_rows(rows: list[list[str]]) -> bool:
    head_text = "\n".join(" ".join(r) for r in rows[:25])
    if "微信支付账单明细" in head_text:
        return True
    for r in rows[:25]:
        joined = " ".join(r)
        if "交易时间" in joined and "交易对方" in joined and "交易单号" in joined and ("支付方式" in joined or "收/支" in joined):
            return True
    return False


def _normalize_tx_time(raw: str) -> str | None:
    s = (raw or "").strip().strip("\t")
    if not s:
        return None
    # Excel 序列日期兜底（如 46000.5）
    if re.fullmatch(r"\d{5}(?:\.\d+)?", s):
        try:
            dt = datetime(1899, 12, 30) + timedelta(days=float(s))
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            return None
    s = s.replace("/", "-")
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:\s+(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?)?", s)
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    hh = int(m.group(4) or 12)
    mm = int(m.group(5) or 0)
    ss = int(m.group(6) or 0)
    return f"{y:04d}-{mo:02d}-{d:02d} {hh:02d}:{mm:02d}:{ss:02d}"


def _parse_amount(raw: str) -> float | None:
    s = (raw or "").replace("¥", "").replace("￥", "").replace(",", "").strip()
    m = MONEY_RE.search(s)
    if not m:
        return None
    try:
        return round_fen(abs(float(m.group(1))))
    except ValueError:
        return None


def parse_wechat_rows(rows: list[list[str]]) -> ParsedBatch:
    """解析微信支付账单二维表为标准 ParsedBatch。"""
    header_idx = -1
    for i, r in enumerate(rows[:35]):
        joined = " ".join(r)
        if "交易时间" in joined and "交易对方" in joined and ("金额" in joined):
            header_idx = i
            break
    if header_idx < 0:
        raise BillParseError("未在微信账单中找到表头行（缺少 交易时间/交易对方/金额）", channel=CHANNEL, parser_version=PARSER_VERSION)

    preamble = "\n".join(" ".join(r) for r in rows[:header_idx])
    date_from: str | None = None
    date_to: str | None = None
    m_range = RANGE_RE.search(preamble)
    if m_range:
        date_from, date_to = m_range.group(1), m_range.group(2)
    declared_count = int(m.group(1)) if (m := DECLARED_COUNT_RE.search(preamble)) else None
    declared_income = round_fen(float(m.group(1).replace(",", ""))) if (m := DECLARED_INCOME_RE.search(preamble)) else None
    declared_expense = round_fen(float(m.group(1).replace(",", ""))) if (m := DECLARED_EXPENSE_RE.search(preamble)) else None

    headers = [c.strip() for c in rows[header_idx]]
    col_map: dict[str, int] = {}
    for idx, h in enumerate(headers):
        if "交易时间" in h:
            col_map["time"] = idx
        elif "交易类型" in h:
            col_map["type"] = idx
        elif "交易对方" in h:
            col_map["cp"] = idx
        elif h == "商品" or "商品" in h:
            col_map["item"] = idx
        elif "收/支" in h:
            col_map["io"] = idx
        elif "金额" in h:
            col_map["amt"] = idx
        elif "支付方式" in h:
            col_map["pay"] = idx
        elif "当前状态" in h or "状态" in h:
            col_map["status"] = idx
        elif "交易单号" in h:
            col_map["order_no"] = idx
        elif "备注" in h:
            col_map["note"] = idx

    def _cell(row: list[str], key: str) -> str:
        idx = col_map.get(key)
        if idx is None or idx >= len(row):
            return ""
        v = row[idx].strip().strip("\t")
        return "" if v == "/" else v

    txs: list[CanonicalTx] = []
    for raw_row in rows[header_idx + 1 :]:
        if not raw_row or not any(c.strip() for c in raw_row):
            continue
        tx_time = _normalize_tx_time(_cell(raw_row, "time"))
        if tx_time is None:
            continue
        abs_amt = _parse_amount(_cell(raw_row, "amt"))
        if abs_amt is None or abs_amt <= 0:
            continue

        tx_type = _cell(raw_row, "type")
        cp = _cell(raw_row, "cp")
        item = _cell(raw_row, "item")
        io_flag = _cell(raw_row, "io")
        pay_method = _cell(raw_row, "pay") or "微信支付"
        status = _cell(raw_row, "status")
        order_no = _cell(raw_row, "order_no")
        note = _cell(raw_row, "note")

        if any(sk in status for sk in SKIP_STATUSES):
            continue

        combined = f"{tx_type} {cp} {item} {status}"
        card_m = CARD_LAST4_RE.search(pay_method)
        card_last4 = card_m.group(1) if card_m else ""

        if any(k in combined for k in REFUND_HINTS) and io_flag != "支出":
            direction = "expense"
            tx_kind = "refund"
            signed = round_fen(abs_amt)
        elif any(k in tx_type for k in REPAY_HINTS):
            direction = "transfer"
            tx_kind = "repayment"
            signed = round_fen(-abs_amt)
        elif io_flag == "支出":
            direction = "expense"
            tx_kind = "expense"
            signed = round_fen(-abs_amt)
        elif io_flag == "收入":
            direction = "income"
            tx_kind = "income"
            signed = round_fen(abs_amt)
        else:
            # 中性交易（'/'）：零钱充值/提现、零钱通互转、信用卡还款等
            direction = "transfer"
            if any(k in combined for k in ("提现", "转出", "还款")):
                tx_kind = "repayment" if "还款" in combined else "transfer"
                signed = round_fen(-abs_amt)
            elif any(k in combined for k in TRANSFER_HINTS):
                tx_kind = "transfer"
                signed = round_fen(abs_amt) if "充值" in combined or "转入" in combined else round_fen(-abs_amt)
            else:
                tx_kind = "transfer"
                signed = round_fen(-abs_amt)

        txs.append(
            CanonicalTx(
                channel=CHANNEL,
                account_key="wallet:wechat",
                tx_time=tx_time,
                posted_date=tx_time[:10],
                amount_yuan=signed,
                direction=direction,
                tx_kind=tx_kind,
                counterparty=cp or tx_type or "微信商户",
                raw_merchant=f"{cp} {item}".strip() or tx_type,
                item=item or note or tx_type,
                summary=tx_type or ("微信支出" if direction == "expense" else "微信账单"),
                pay_method=pay_method,
                pay_channel="微信支付",
                order_no=order_no,
                card_last4=card_last4,
                raw_row={"type": tx_type, "io": io_flag, "status": status, "note": note},
            )
        )

    if not txs:
        raise BillParseError("微信账单未解析到任何有效流水", channel=CHANNEL, parser_version=PARSER_VERSION)

    dates = [t.tx_time[:10] for t in txs]
    d_from = date_from or min(dates)
    d_to = date_to or max(dates)
    period = d_to[:7] if d_from[:7] == d_to[:7] else f"{d_from}~{d_to}"

    return ParsedBatch(
        channel=CHANNEL,
        institution="微信支付",
        account_type="wallet",
        account_key="wallet:wechat",
        account_display_name="微信支付",
        card_last4="",
        bill_period=period,
        parser_version=PARSER_VERSION,
        transactions=tuple(txs),
        date_from=d_from,
        date_to=d_to,
        declared_tx_count=declared_count,
        declared_income_yuan=declared_income,
        declared_expense_yuan=declared_expense,
    )


def verify_wechat_batch(batch: ParsedBatch) -> ReconcileResult:
    """L0 微信表头汇总核平（存在表头声明支出/收入总额时校验，容差 <= 0.01 元）。"""
    parsed_exp = round_fen(
        sum(-t.amount_yuan for t in batch.transactions if t.raw_row.get("io") == "支出")
    )
    parsed_inc = round_fen(
        sum(abs(t.amount_yuan) for t in batch.transactions if t.raw_row.get("io") == "收入")
    )
    if batch.declared_expense_yuan is not None:
        exp_diff = round_fen(parsed_exp - batch.declared_expense_yuan)
        inc_diff = (
            round_fen(parsed_inc - batch.declared_income_yuan)
            if batch.declared_income_yuan is not None
            else 0.0
        )
        ok = abs(exp_diff) <= 0.01 and abs(inc_diff) <= 0.01
        formula = f"解析支出 {parsed_exp:.2f} vs 表头 {batch.declared_expense_yuan:.2f}；解析收入 {parsed_inc:.2f}"
        if batch.declared_income_yuan is not None:
            formula += f" vs 表头 {batch.declared_income_yuan:.2f}"
        diff = exp_diff if abs(exp_diff) >= abs(inc_diff) else inc_diff
        msg = f"微信账单 {batch.bill_period} 表头已核平（{len(batch.transactions)} 笔，差额 {diff:.2f} 元）" if ok else f"微信账单表头未核平：{formula}"
        return ReconcileResult(ok=ok, parsed_net_yuan=parsed_exp, expected_yuan=batch.declared_expense_yuan, diff_yuan=diff, formula=formula, message=msg)

    return ReconcileResult(
        ok=True,
        parsed_net_yuan=parsed_exp,
        expected_yuan=parsed_exp,
        diff_yuan=0.0,
        formula=f"解析 {len(batch.transactions)} 笔，支出合计 {parsed_exp:.2f}",
        message=f"微信账单 {batch.bill_period} 解析完成（{len(batch.transactions)} 笔）",
    )
