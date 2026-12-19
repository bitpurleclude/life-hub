# -*- coding: utf-8 -*-
"""银行对账单模块演示数据（全部编造，不含任何真实卡号、邮箱或个人流水）。"""
from __future__ import annotations

from lifehub.ledger import Ledger


def seed_demo_statements(led: Ledger) -> None:
    """向演示账本写入纯编造的招行/工行示例账单与同步状态（供契约导出与前端预览）。"""
    if led.list_statements(limit=1):
        return
    with led.lock:
        led.conn.execute(
            "INSERT INTO bill_statements(bank_code, bill_period, cycle_start, cycle_end, due_date, currency, "
            "prev_balance_yuan, new_charges_yuan, payments_credits_yuan, statement_total_yuan, parsed_net_yuan, "
            "reconcile_diff_yuan, tx_count, status, parser_version, email_message_id, email_subject, email_from, "
            "email_date, eml_sha256, eml_path, error_message, imported_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "cmb_credit", "2026-11", "2026-10-15", "2026-11-14", "2026-12-03", "CNY",
                2180.00, 1845.60, 2180.00, 1845.60, 1845.60, 0.0, 14, "imported", "cmb_html_v1",
                "<demo-cmb-202611@example.invalid>", "示例·招商银行信用卡2026年11月电子账单",
                "demo-forward@example.invalid", "2026-11-15 08:10:00",
                "demo_cmb_202611_" + "0" * 48, "(演示，未保存原件)", "", "2026-11-15T09:00:12",
            ),
        )
        led.conn.execute(
            "INSERT INTO bill_statements(bank_code, bill_period, cycle_start, cycle_end, due_date, currency, "
            "prev_balance_yuan, new_charges_yuan, payments_credits_yuan, statement_total_yuan, parsed_net_yuan, "
            "reconcile_diff_yuan, tx_count, status, parser_version, email_message_id, email_subject, email_from, "
            "email_date, eml_sha256, eml_path, error_message, imported_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "icbc_credit", "2026-11", "2026-10-20", "2026-11-19", "2026-12-14", "CNY",
                0.00, 320.00, 320.00, 0.00, 0.00, 0.0, 3, "imported", "icbc_html_v1",
                "<demo-icbc-202611@example.invalid>", "示例·工商银行牡丹卡2026年11月对账单",
                "demo-forward@example.invalid", "2026-11-20 08:30:00",
                "demo_icbc_202611_" + "0" * 47, "(演示，未保存原件)", "", "2026-11-20T09:00:08",
            ),
        )
        led.conn.execute(
            "INSERT INTO mail_sync_state(mailbox_key, uidvalidity, last_uid, last_sync_at, last_status, last_error) "
            "VALUES(?,?,?,?,?,?)",
            ("demo-imap:INBOX", 10001, 42, "2026-12-10T09:00:05", "ok", ""),
        )
        led.conn.execute(
            "INSERT INTO mail_sync_runs(started_at, finished_at, trigger, emails_scanned, statements_new, "
            "statements_failed, tx_inserted, tx_deduped, status, summary) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                "2026-12-10T09:00:00", "2026-12-10T09:00:05", "scheduled", 2, 2, 0, 17, 1, "ok",
                "示例同步：扫描 2 封邮件，入账 2 份示例账单（17 笔流水，跨源去重 1 笔）",
            ),
        )
        led.conn.commit()
