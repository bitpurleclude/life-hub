# -*- coding: utf-8 -*-
"""储蓄卡流水 PDF / CSV 适配器（纯函数）：支持主流银行流水表格解析与逐笔余额连续性硬核平。"""
from __future__ import annotations

import re

from lifehub.core.billing.types import BillParseError, CanonicalTx, ParsedBatch, ReconcileResult
from lifehub.core.finance import round_fen
from lifehub.core.statements.merchant import clean_merchant

CHANNEL = "bank_debit"
PARSER_VERSION = "debit_pdf_v1"

BANK_INSTITUTIONS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("cmb", "招商银行", ("招商银行", "招行", "CMB")),
    ("icbc", "工商银行", ("工商银行", "工行", "ICBC")),
    ("ccb", "建设银行", ("建设银行", "建行", "CCB")),
    ("abc", "农业银行", ("农业银行", "农行", "ABC")),
    ("boc", "中国银行", ("中国银行", "中行", "BOC")),
    ("bocom", "交通银行", ("交通银行", "交行", "BOCOM")),
    ("psbc", "邮储银行", ("邮政储蓄银行", "邮储银行", "PSBC")),
    ("rcb", "农商银行", ("农村商业银行", "农商银行", "农商行", "农村信用社", "农信")),
    ("pab", "平安银行", ("平安银行",)),
    ("citic", "中信银行", ("中信银行",)),
    ("cib", "兴业银行", ("兴业银行",)),
    ("spdb", "浦发银行", ("浦发银行", "浦东发展银行")),
    ("cmbc", "民生银行", ("民生银行",)),
    ("ceb", "光大银行", ("光大银行",)),
    ("cgb", "广发银行", ("广发银行",)),
)

DATE_RE = re.compile(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?(?:\s+(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?)?")
COMPACT_DATE_RE = re.compile(r"^(20\d{2})(\d{2})(\d{2})$")
MONEY_RE = re.compile(r"([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?)")
CARD_NUM_RE = re.compile(r"(?:卡号|账号|账户|户号|Account)\s*[:：]?\s*[0-9*＊xX\-\s]{6,26}?(\d{4})\b")

REPAY_HINTS = ("信用卡还款", "还信用卡", "掌上生活", "牡丹卡", "花呗还款", "白条还款", "自动还款")
TRANSFER_HINTS = ("零钱充值", "零钱提现", "零钱通", "余额宝", "本人", "他卡", "同名", "活期转", "转存")
INCOME_HINTS = ("工资", "代发", "薪资", "奖金", "社保", "补贴", "公积金", "结息", "利息")


def detect_debit_bank(text: str, filename: str = "") -> tuple[str, str]:
    haystack = f"{filename}\n{(text or '')[:4000]}"
    for code, name, kws in BANK_INSTITUTIONS:
        if any(k in haystack for k in kws):
            return code, name
    return "bank", "储蓄卡"


def detect_card_last4(text: str, filename: str = "") -> str:
    for src in (text[:4000], filename):
        if m := CARD_NUM_RE.search(src):
            return m.group(1)
        m2 = re.search(r"[*＊]{4,}\s*(\d{4})\b", src)
        if m2:
            return m2.group(1)
    return ""


def _parse_date_time(raw: str) -> str | None:
    s = (raw or "").strip()
    if not s:
        return None
    if m := DATE_RE.search(s):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1990 <= y <= 2100 and 1 <= mo <= 12 and 1 <= d <= 31:
            hh = int(m.group(4) or 12)
            mm = int(m.group(5) or 0)
            ss = int(m.group(6) or 0)
            return f"{y:04d}-{mo:02d}-{d:02d} {hh:02d}:{mm:02d}:{ss:02d}"
    if m2 := COMPACT_DATE_RE.match(s):
        y, mo, d = int(m2.group(1)), int(m2.group(2)), int(m2.group(3))
        if 1990 <= y <= 2100 and 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d} 12:00:00"
    return None


def _parse_money_cell(raw: str) -> float | None:
    s = (raw or "").replace("¥", "").replace("￥", "").replace("RMB", "").replace("CNY", "").replace(" ", "").strip()
    if not s or s in {"-", "--", "/"}:
        return None
    m = MONEY_RE.search(s)
    if not m:
        return None
    try:
        return round_fen(float(m.group(1).replace(",", "")))
    except ValueError:
        return None


def _detect_col_map(header: list[str]) -> dict[str, int]:
    cmap: dict[str, int] = {}
    for idx, h in enumerate(header):
        cell = re.sub(r"\s+", "", h)
        if any(k in cell for k in ("交易日期", "记账日期", "日期", "交易时间")):
            cmap.setdefault("date", idx)
        elif any(k in cell for k in ("余额", "账户余额", "联机余额")):
            cmap.setdefault("balance", idx)
        elif any(k in cell for k in ("收入", "贷方", "存入", "转入")) and "支出" not in cell and "借" not in cell:
            cmap.setdefault("credit", idx)
        elif any(k in cell for k in ("支出", "借方", "取出", "转出")) and "收入" not in cell and "贷" not in cell:
            cmap.setdefault("debit", idx)
        elif any(k in cell for k in ("交易金额", "发生额", "金额")):
            cmap.setdefault("amount", idx)
        elif any(k in cell for k in ("收支", "借贷", "方向", "标识")):
            cmap.setdefault("side", idx)
        elif any(k in cell for k in ("对手", "对方户名", "对方名称", "交易场所", "商户")):
            cmap.setdefault("cp", idx)
        elif any(k in cell for k in ("摘要", "交易类型", "业务类型", "附言", "备注", "用途")):
            if "summary" not in cmap:
                cmap["summary"] = idx
            elif "note" not in cmap:
                cmap["note"] = idx
    return cmap


def _classify_debit_direction(signed_amt: float, summary: str, cp: str, note: str) -> tuple[str, str]:
    combined = f"{summary} {cp} {note}"
    if any(k in combined for k in REPAY_HINTS):
        return "transfer", "repayment"
    if any(k in combined for k in TRANSFER_HINTS):
        return "transfer", "transfer"
    if signed_amt > 0:
        if any(k in combined for k in ("退款", "退货", "冲正")):
            return "expense", "refund"
        if any(k in combined for k in INCOME_HINTS):
            return "income", "income"
        return "income", "income"
    return "expense", "expense"


def _order_chronologically_by_balance(items: list[dict]) -> list[dict]:
    """根据相邻余额连续性自动判定原表是正序还是倒序，统一输出时间正序。"""
    if len(items) < 2:
        return items
    fwd_hits = 0
    rev_hits = 0
    for i in range(1, len(items)):
        b_prev, a_cur, b_cur = items[i - 1]["balance"], items[i]["amount"], items[i]["balance"]
        if b_prev is not None and b_cur is not None and abs((b_prev + a_cur) - b_cur) <= 0.01:
            fwd_hits += 1
        a_prev = items[i - 1]["amount"]
        if b_prev is not None and b_cur is not None and abs((b_cur + a_prev) - b_prev) <= 0.01:
            rev_hits += 1
    if rev_hits > fwd_hits:
        return list(reversed(items))
    return items


def parse_debit_pdf(
    full_text: str,
    pages_tables: tuple[tuple[tuple[str, ...], ...], ...],
    *,
    filename: str = "",
) -> tuple[ParsedBatch, ReconcileResult]:
    """解析储蓄卡流水 PDF（支持多页表格与无框线文本兜底），并执行逐笔余额链核平。"""
    bank_code, institution = detect_debit_bank(full_text, filename)
    card_last4 = detect_card_last4(full_text, filename)
    acct_key = f"debit:{bank_code}:{card_last4}" if card_last4 else f"debit:{bank_code}"
    display_name = f"{institution}储蓄卡({card_last4})" if card_last4 else f"{institution}储蓄卡"

    raw_items: list[dict] = []
    active_cmap: dict[str, int] = {}

    for page_rows in pages_tables:
        for row_tuple in page_rows:
            row = [c.strip() for c in row_tuple]
            if not any(row):
                continue
            cand_map = _detect_col_map(row)
            if "date" in cand_map and ("amount" in cand_map or "credit" in cand_map or "debit" in cand_map):
                active_cmap = cand_map
                continue
            if not active_cmap:
                continue

            def _c(k: str) -> str:
                i = active_cmap.get(k)
                return row[i].strip() if (i is not None and i < len(row)) else ""

            tx_time = _parse_date_time(_c("date"))
            if tx_time is None:
                continue

            signed_amt: float | None = None
            if "amount" in active_cmap:
                val = _parse_money_cell(_c("amount"))
                if val is not None:
                    side = _c("side")
                    if any(k in side for k in ("支", "借", "出", "DR")):
                        signed_amt = -abs(val)
                    elif any(k in side for k in ("收", "贷", "入", "CR")):
                        signed_amt = abs(val)
                    else:
                        signed_amt = val
            else:
                cr = _parse_money_cell(_c("credit"))
                dr = _parse_money_cell(_c("debit"))
                if cr is not None and abs(cr) > 0:
                    signed_amt = abs(cr)
                elif dr is not None and abs(dr) > 0:
                    signed_amt = -abs(dr)

            if signed_amt is None or abs(signed_amt) < 0.005:
                continue

            bal = _parse_money_cell(_c("balance")) if "balance" in active_cmap else None
            cp_raw = _c("cp")
            summary = _c("summary")
            note = _c("note")
            raw_items.append(
                {
                    "tx_time": tx_time,
                    "amount": round_fen(signed_amt),
                    "balance": bal,
                    "cp": cp_raw,
                    "summary": summary,
                    "note": note,
                    "raw_cols": row,
                }
            )

    # 无框线 PDF 兜底：匹配行首日期 + 尾部金额 + 余额
    if not raw_items:
        line_re = re.compile(
            r"^(\d{4}[-/.]\d{2}[-/.]\d{2}(?:\s+\d{2}:\d{2}(?::\d{2})?)?)\s+(.+?)\s+"
            r"([+-]?\d[\d,]*\.\d{2})\s+(\d[\d,]*\.\d{2})$"
        )
        for line in (full_text or "").splitlines():
            m = line_re.match(line.strip())
            if not m:
                continue
            tx_time = _parse_date_time(m.group(1))
            amt = _parse_money_cell(m.group(3))
            bal = _parse_money_cell(m.group(4))
            if tx_time and amt is not None:
                desc = m.group(2).strip()
                raw_items.append(
                    {
                        "tx_time": tx_time,
                        "amount": round_fen(amt),
                        "balance": bal,
                        "cp": desc,
                        "summary": desc,
                        "note": "",
                        "raw_cols": [m.group(1), desc, m.group(3), m.group(4)],
                    }
                )

    if not raw_items:
        raise BillParseError(
            f"未能从 {institution} 储蓄卡 PDF 提取到有效交易流水",
            channel=CHANNEL,
            parser_version=PARSER_VERSION,
        )

    ordered = _order_chronologically_by_balance(raw_items)

    # 若首行无符号（部分银行表不含正负号仅靠余额变化推方向），结合余额差推导符号
    for i in range(1, len(ordered)):
        b_prev, b_cur, amt = ordered[i - 1]["balance"], ordered[i]["balance"], ordered[i]["amount"]
        if b_prev is not None and b_cur is not None and abs((b_prev + amt) - b_cur) > 0.01:
            if abs((b_prev - amt) - b_cur) <= 0.01:
                ordered[i]["amount"] = round_fen(-amt)

    txs: list[CanonicalTx] = []
    for item in ordered:
        raw_desc = " ".join(x for x in (item["cp"], item["summary"], item["note"]) if x).strip()
        pay_channel, cleaned_merchant = clean_merchant(item["cp"] or item["summary"])
        direction, tx_kind = _classify_debit_direction(item["amount"], item["summary"], item["cp"], item["note"])
        txs.append(
            CanonicalTx(
                channel=CHANNEL,
                account_key=acct_key,
                tx_time=item["tx_time"],
                posted_date=item["tx_time"][:10],
                amount_yuan=item["amount"],
                direction=direction,
                tx_kind=tx_kind,
                counterparty=cleaned_merchant or item["summary"] or institution,
                raw_merchant=raw_desc,
                item=item["note"] or item["summary"] or raw_desc,
                summary=item["summary"] or ("储蓄卡支出" if item["amount"] < 0 else "储蓄卡入账"),
                pay_method=display_name,
                pay_channel=pay_channel if pay_channel != "直刷" else "储蓄卡",
                balance_yuan=item["balance"],
                card_last4=card_last4,
                raw_row={"cols": item["raw_cols"]},
            )
        )

    dates = [t.tx_time[:10] for t in txs]
    d_from, d_to = min(dates), max(dates)
    period = d_to[:7] if d_from[:7] == d_to[:7] else f"{d_from}~{d_to}"

    opening: float | None = None
    closing: float | None = None
    if txs[0].balance_yuan is not None:
        opening = round_fen(txs[0].balance_yuan - txs[0].amount_yuan)
    if txs[-1].balance_yuan is not None:
        closing = txs[-1].balance_yuan

    batch = ParsedBatch(
        channel=CHANNEL,
        institution=institution,
        account_type="debit",
        account_key=acct_key,
        account_display_name=display_name,
        card_last4=card_last4,
        bill_period=period,
        parser_version=PARSER_VERSION,
        transactions=tuple(txs),
        date_from=d_from,
        date_to=d_to,
        opening_balance_yuan=opening,
        closing_balance_yuan=closing,
    )
    return batch, verify_debit_batch(batch)


def verify_debit_batch(batch: ParsedBatch) -> ReconcileResult:
    """L0 储蓄卡硬核平：校验期初 + 流水和 = 期末，并逐笔检查余额链连续性（容差 <= 0.01 元）。"""
    flow_sum = round_fen(sum(t.amount_yuan for t in batch.transactions))
    if batch.opening_balance_yuan is None or batch.closing_balance_yuan is None:
        return ReconcileResult(
            ok=True,
            parsed_net_yuan=flow_sum,
            expected_yuan=flow_sum,
            diff_yuan=0.0,
            formula=f"共 {len(batch.transactions)} 笔（无余额列，跳过余额链校验）",
            message=f"{batch.account_display_name} 流水解析完成（{len(batch.transactions)} 笔）",
        )

    broken_steps = 0
    for i in range(1, len(batch.transactions)):
        prev_b = batch.transactions[i - 1].balance_yuan
        cur_b = batch.transactions[i].balance_yuan
        if prev_b is not None and cur_b is not None:
            if abs((prev_b + batch.transactions[i].amount_yuan) - cur_b) > 0.01:
                broken_steps += 1

    expected_closing = round_fen(batch.opening_balance_yuan + flow_sum)
    diff = round_fen(expected_closing - batch.closing_balance_yuan)
    ok = abs(diff) <= 0.01 and broken_steps == 0
    formula = f"期初 {batch.opening_balance_yuan:.2f} + 流水 {flow_sum:+.2f} = {expected_closing:.2f} vs 期末 {batch.closing_balance_yuan:.2f}"
    if ok:
        msg = f"{batch.account_display_name} 余额链已核平（{len(batch.transactions)} 笔，差额 {diff:.2f} 元）"
    else:
        msg = f"{batch.account_display_name} 余额链未核平：{formula}（差额 {diff:+.2f} 元，断链 {broken_steps} 处）"
    return ReconcileResult(
        ok=ok,
        parsed_net_yuan=expected_closing,
        expected_yuan=batch.closing_balance_yuan,
        diff_yuan=diff,
        formula=formula,
        message=msg,
    )
