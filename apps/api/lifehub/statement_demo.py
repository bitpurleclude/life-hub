# -*- coding: utf-8 -*-
"""全渠道账单中心演示数据（100% 虚构，不含任何真实卡号、密码、邮箱或个人流水）。"""
from __future__ import annotations

from lifehub.ledger import Ledger


def seed_demo_statements(led: Ledger) -> None:
    """向演示账本写入纯编造的多账户、全渠道账单、待解锁加密 PDF 与脱敏密码簿示例。"""
    if led.list_statements(limit=1) and led.list_bill_documents(limit=1):
        return
    with led.lock:
        if not led.list_statements(limit=1):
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

        if not led.list_accounts():
            demo_accounts = [
                ("debit:demo:1024", "示例银行", "debit", "示例工资储蓄卡(1024)", "1024"),
                ("credit:cmb_credit:2048", "招商银行", "credit", "招行信用卡(2048)", "2048"),
                ("credit:icbc_credit:4096", "工商银行", "credit", "工行信用卡(4096)", "4096"),
                ("wallet:wechat", "微信支付", "wallet", "微信支付", ""),
                ("wallet:alipay", "支付宝", "wallet", "支付宝", ""),
            ]
            for key, inst, atype, name, last4 in demo_accounts:
                led.conn.execute(
                    "INSERT OR IGNORE INTO accounts(account_key, institution, account_type, display_name, card_last4, currency, enabled, created_at, updated_at) "
                    "VALUES(?,?,?,?,?,'CNY',1,'2026-11-01T09:00:00','2026-12-10T09:00:00')",
                    (key, inst, atype, name, last4),
                )

        if not led.list_bill_documents(limit=1):
            acct_map = {r["account_key"]: int(r["id"]) for r in led.conn.execute("SELECT id, account_key FROM accounts").fetchall()}
            demo_docs = [
                (
                    "web_upload", "bank_debit", acct_map.get("debit:demo:1024"), "debit:demo:1024",
                    "示例银行储蓄卡流水_202611_加密.pdf", "pdf", "demo_doc_debit_locked_" + "0" * 42,
                    "(演示原件)", 1, "none", "needs_password", "2026-11", None, None, None,
                    None, None, None, None, None, 0, 0, 0, 0, "debit_pdf_v1", "",
                    "该 PDF 受密码保护，可在此手填密码或粘贴密码截图自动解锁（演示模式输入任意密码即可预览解锁）",
                    "2026-12-10T08:50:00",
                ),
                (
                    "web_upload", "wechat", acct_map.get("wallet:wechat"), "wallet:wechat",
                    "微信支付账单_202611.zip", "zip", "demo_doc_wechat_202611_" + "0" * 41,
                    "(演示原件)", 1, "vlm_screenshot", "imported", "2026-11", "2026-11-01", "2026-11-30", None,
                    None, None, None, 1280.40, 0.0, 26, 26, 0, 4, "wechat_v1", "", "",
                    "2026-12-02T20:15:00",
                ),
                (
                    "web_upload", "alipay", acct_map.get("wallet:alipay"), "wallet:alipay",
                    "支付宝账单_202611.zip", "zip", "demo_doc_alipay_202611_" + "0" * 41,
                    "(演示原件)", 1, "manual_input", "imported", "2026-11", "2026-11-01", "2026-11-30", None,
                    None, None, None, 960.00, 0.0, 18, 18, 0, 3, "alipay_v1", "", "",
                    "2026-12-02T20:20:00",
                ),
                (
                    "mail_imap", "cmb_credit", acct_map.get("credit:cmb_credit:2048"), "credit:cmb_credit:2048",
                    "招行信用卡_2026-11.eml", "eml", "demo_cmb_202611_" + "0" * 48,
                    "(演示，未保存原件)", 0, "none", "imported", "2026-11", "2026-10-15", "2026-11-14", "2026-12-03",
                    None, None, 1845.60, 1845.60, 0.0, 14, 14, 0, 5, "cmb_html_v1",
                    "示例·招商银行信用卡2026年11月电子账单", "", "2026-11-15T09:00:12",
                ),
                (
                    "mail_imap", "icbc_credit", acct_map.get("credit:icbc_credit:4096"), "credit:icbc_credit:4096",
                    "工行牡丹卡_2026-11.pdf", "pdf", "demo_icbc_202611_" + "0" * 47,
                    "(演示，未保存原件)", 1, "vault_auto", "imported", "2026-11", "2026-10-20", "2026-11-19", "2026-12-14",
                    None, None, 0.00, 0.00, 0.0, 3, 3, 0, 1, "icbc_pdf_v1",
                    "示例·工商银行牡丹卡2026年11月对账单", "", "2026-11-20T09:00:08",
                ),
            ]
            for d in demo_docs:
                led.conn.execute(
                    "INSERT OR IGNORE INTO bill_documents(source_type, channel, account_id, account_key, orig_filename, "
                    "file_format, file_sha256, stored_path, is_encrypted, unlock_method, status, bill_period, date_from, "
                    "date_to, due_date, opening_balance_yuan, closing_balance_yuan, statement_total_yuan, parsed_net_yuan, "
                    "reconcile_diff_yuan, rows_total, rows_new, rows_dup, rows_cross_deduped, parser_version, "
                    "email_subject, error_message, imported_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    d,
                )

        if not led.list_secrets():
            icbc_acc = led.conn.execute("SELECT id FROM accounts WHERE account_key='credit:icbc_credit:4096'").fetchone()
            led.conn.execute(
                "INSERT INTO account_secrets(scope, account_id, institution, label, ciphertext_b64, hint, last_used_at, created_at) "
                "VALUES('account', ?, '工商银行', '示例·工行PDF固定查询密码', 'ZGVtb19jaXBoZXJ0ZXh0', '演示条目（非真实密码）', '2026-11-20T09:00:08', '2026-11-01T10:00:00')",
                (int(icbc_acc["id"]) if icbc_acc else None,),
            )

        led.conn.commit()
