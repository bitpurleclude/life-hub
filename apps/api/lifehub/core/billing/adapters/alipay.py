# -*- coding: utf-8 -*-
"""支付宝账单适配器（纯函数）：支持 GB18030/UTF-8 导出 CSV，兼容新旧版表头与汇总核平。"""
from __future__ import annotations

import re

from lifehub.core.billing.adapters.wechat import CARD_LAST4_RE, MONEY_RE, _normalize_tx_time, decode_csv_rows
from lifehub.core.billing.types import BillParseError, CanonicalTx, ParsedBatch, ReconcileResult
from lifehub.core.finance import round_fen

CHANNEL = "alipay"
PARSER_VERSION = "alipay_v1"

DECLARED_COUNT_RE = re.compile(r"共\s*(\d+)\s*笔记录")
DECLARED_EXPENSE_RE = re.compile(r"支出\s*[:：]\s*\d+\s*笔\s*([0-9,]+\.\d{1,2})\s*元")
DECLARED_INCOME_RE = re.compile(r"收入\s*[:：]\s*\d+\s*笔\s*([0-9,]+\.\d{1,2})\s*元")
RANGE_RE = re.compile(r"起始时间\s*[:：]\s*\[(\d{4}-\d{2}-\d{2})[^\]]*\]\s*终止时间\s*[:：]\s*\[(\d{4}-\d{2}-\d{2})[^\]]*\]")

SKIP_STATUSES = ("交易关闭", "等待付款", "已关闭", "解冻成功", "冻结成功", "撤销", "支付失败")
REFUND_HINTS = ("退款", "退货", "退回")
REPAY_HINTS = ("花呗还款", "信用卡还款", "借呗还款", "还花呗")
TRANSFER_HINTS = ("余额宝", "充值", "提现", "转入", "转出", "转账")


def is_alipay_rows(rows: list[list[str]]) -> bool:
    head_text = "\n".join(" ".join(r) for r in rows[:30])
    if "支付宝" in head_text and ("交易明细" in head_text or "账单明细" in head_text or "收/付款方式" in head_text):
        return True
    for r in rows[:30]:
        joined = " ".join(r)
        if "交易时间" in joined and ("交易对方" in joined or "交易分类" in joined) and ("收/付款方式" in joined or "交易订单号" in joined):
            return True
    return False


def _parse_amount(raw: str) -> float | None:
    s = (raw or "").replace("¥", "").replace("￥", "").replace(",", "").strip()
    m = MONEY_RE.search(s)
    if not m:
        return None
    try:
        return round_fen(abs(float(m.group(1))))
    except ValueError:
        return None


def parse_alipay_bytes(raw_bytes: bytes) -> ParsedBatch:
    return parse_alipay_rows(decode_csv_rows(raw_bytes))


def parse_alipay_rows(rows: list[list[str]]) -> ParsedBatch:
    header_idx = -1
    for i, r in enumerate(rows[:40]):
        joined = " ".join(r)
        if ("交易时间" in joined or "交易创建时间" in joined) and ("金额" in joined) and ("收/支" in joined or "交易状态" in joined):
            header_idx = i
            break
    if header_idx < 0:
        raise BillParseError("未在支付宝账单中找到表头行（缺少 交易时间/金额/收支）", channel=CHANNEL, parser_version=PARSER_VERSION)

    preamble = "\n".join(" ".join(r) for r in rows[:header_idx])
    date_from: str | None = None
    date_to: str | None = None
    if m_range := RANGE_RE.search(preamble):
        date_from, date_to = m_range.group(1), m_range.group(2)
    declared_count = int(m.group(1)) if (m := DECLARED_COUNT_RE.search(preamble)) else None
    declared_income = round_fen(float(m.group(1).replace(",", ""))) if (m := DECLARED_INCOME_RE.search(preamble)) else None
    declared_expense = round_fen(float(m.group(1).replace(",", ""))) if (m := DECLARED_EXPENSE_RE.search(preamble)) else None

    headers = [c.strip() for c in rows[header_idx]]
    col_map: dict[str, int] = {}
    for idx, h in enumerate(headers):
        if "交易时间" in h or "交易创建时间" in h:
            col_map.setdefault("time", idx)
        elif "交易分类" in h or "类型" == h:
            col_map["cat"] = idx
        elif "交易对方" in h:
            col_map["cp"] = idx
        elif "商品说明" in h or "商品名称" in h:
            col_map["item"] = idx
        elif "收/支" in h:
            col_map["io"] = idx
        elif "金额" in h:
            col_map["amt"] = idx
        elif "收/付款方式" in h or "支付方式" in h:
            col_map["pay"] = idx
        elif "交易状态" in h:
            col_map["status"] = idx
        elif "交易订单号" in h or "交易号" in h:
            col_map.setdefault("order_no", idx)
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

        cat_hint = _cell(raw_row, "cat")
        cp = _cell(raw_row, "cp")
        item = _cell(raw_row, "item")
        io_flag = _cell(raw_row, "io")
        pay_method = _cell(raw_row, "pay") or "支付宝"
        status = _cell(raw_row, "status")
        order_no = _cell(raw_row, "order_no")
        note = _cell(raw_row, "note")

        if any(sk in status for sk in SKIP_STATUSES):
            continue

        combined = f"{cat_hint} {cp} {item} {status}"
        card_m = CARD_LAST4_RE.search(pay_method)
        card_last4 = card_m.group(1) if card_m else ""

        if any(k in combined for k in REFUND_HINTS) and io_flag != "支出":
            direction = "expense"
            tx_kind = "refund"
            signed = round_fen(abs_amt)
        elif any(k in combined for k in REPAY_HINTS):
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
            # 不计收支（余额宝/理财/还款/自转等）
            direction = "transfer"
            tx_kind = "repayment" if "还款" in combined else "transfer"
            if any(k in combined for k in ("提现", "转出", "还款")):
                signed = round_fen(-abs_amt)
            elif any(k in combined for k in TRANSFER_HINTS):
                signed = round_fen(abs_amt) if ("转入" in combined or "收益" in combined or "充值" in combined) else round_fen(-abs_amt)
            else:
                signed = round_fen(-abs_amt)

        txs.append(
            CanonicalTx(
                channel=CHANNEL,
                account_key="wallet:alipay",
                tx_time=tx_time,
                posted_date=tx_time[:10],
                amount_yuan=signed,
                direction=direction,
                tx_kind=tx_kind,
                counterparty=cp or cat_hint or "支付宝商户",
                raw_merchant=f"{cp} {item}".strip() or cat_hint,
                item=item or note or cat_hint,
                summary=cat_hint or ("支付宝支出" if direction == "expense" else "支付宝账单"),
                pay_method=pay_method,
                pay_channel="支付宝",
                order_no=order_no,
                card_last4=card_last4,
                raw_row={"cat": cat_hint, "io": io_flag, "status": status, "note": note},
            )
        )

    if not txs:
        raise BillParseError("支付宝账单未解析到任何有效流水", channel=CHANNEL, parser_version=PARSER_VERSION)

    dates = [t.tx_time[:10] for t in txs]
    d_from = date_from or min(dates)
    d_to = date_to or max(dates)
    period = d_to[:7] if d_from[:7] == d_to[:7] else f"{d_from}~{d_to}"

    return ParsedBatch(
        channel=CHANNEL,
        institution="支付宝",
        account_type="wallet",
        account_key="wallet:alipay",
        account_display_name="支付宝",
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


def verify_alipay_batch(batch: ParsedBatch) -> ReconcileResult:
    """L0 支付宝表头汇总核平。"""
    parsed_exp = round_fen(sum(-t.amount_yuan for t in batch.transactions if t.raw_row.get("io") == "支出"))
    parsed_inc = round_fen(sum(abs(t.amount_yuan) for t in batch.transactions if t.raw_row.get("io") == "收入"))
    if batch.declared_expense_yuan is not None:
        exp_diff = round_fen(parsed_exp - batch.declared_expense_yuan)
        inc_diff = round_fen(parsed_inc - batch.declared_income_yuan) if batch.declared_income_yuan is not None else 0.0
        ok = abs(exp_diff) <= 0.01 and abs(inc_diff) <= 0.01
        formula = f"解析支出 {parsed_exp:.2f} vs 表头 {batch.declared_expense_yuan:.2f}"
        if batch.declared_income_yuan is not None:
            formula += f"；解析收入 {parsed_inc:.2f} vs 表头 {batch.declared_income_yuan:.2f}"
        diff = exp_diff if abs(exp_diff) >= abs(inc_diff) else inc_diff
        msg = f"支付宝账单 {batch.bill_period} 表头已核平（{len(batch.transactions)} 笔，差额 {diff:.2f} 元）" if ok else f"支付宝账单表头未核平：{formula}"
        return ReconcileResult(ok=ok, parsed_net_yuan=parsed_exp, expected_yuan=batch.declared_expense_yuan, diff_yuan=diff, formula=formula, message=msg)

    return ReconcileResult(
        ok=True,
        parsed_net_yuan=parsed_exp,
        expected_yuan=parsed_exp,
        diff_yuan=0.0,
        formula=f"解析 {len(batch.transactions)} 笔，支出合计 {parsed_exp:.2f}",
        message=f"支付宝账单 {batch.bill_period} 解析完成（{len(batch.transactions)} 笔）",
    )
