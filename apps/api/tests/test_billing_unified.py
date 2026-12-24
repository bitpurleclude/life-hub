# -*- coding: utf-8 -*-
"""全渠道统一账单引擎测试：加密探测与解锁、密码簿、云端 VLM 截图提密、微信/支付宝/储蓄卡/工行 PDF 解析、方案 A 双向消重与接口端到端。

全部测试数据均为 100% 虚构样本，不含任何真实卡号、密码或个人流水。
"""
from __future__ import annotations

import io
import json
import sqlite3
from pathlib import Path

import pypdf
import pyzipper
from fastapi.testclient import TestClient

from lifehub.api.main import create_app
from lifehub.bill_pipeline import BillPipeline
from lifehub.core.billing.adapters.alipay import parse_alipay_bytes, verify_alipay_batch
from lifehub.core.billing.adapters.credit_cards import is_icbc_credit_pdf, parse_icbc_pdf_statement
from lifehub.core.billing.adapters.debit_pdf import parse_debit_pdf
from lifehub.core.billing.adapters.wechat import decode_csv_rows, parse_wechat_rows, verify_wechat_batch
from lifehub.core.billing.reconcile import verify_account_balance_chains
from lifehub.infra.decrypt import decrypt_pdf_bytes, decrypt_zip_bytes, probe_encryption
from lifehub.infra.secret_vault import SecretVault, SecretVaultError, generate_master_key
from lifehub.ledger import Ledger, connect
from lifehub.settings import DEMO_ROOT, Settings


def _make_aes_zip(inner_name: str, inner_bytes: bytes, password: str) -> bytes:
    buf = io.BytesIO()
    with pyzipper.AESZipFile(buf, "w", compression=pyzipper.ZIP_DEFLATED, encryption=pyzipper.WZ_AES) as zf:
        zf.setpassword(password.encode("utf-8"))
        zf.writestr(inner_name, inner_bytes)
    return buf.getvalue()


def _make_encrypted_pdf(password: str) -> bytes:
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt(password)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _sample_wechat_csv() -> bytes:
    text = (
        "微信支付账单明细,,,,,,,,,\n"
        "起始时间：[2026-11-01 00:00:00] 终止时间：[2026-11-30 23:59:59],,,,,,,,,\n"
        "共3笔记录,,,,,,,,,\n"
        "收入：0笔 0.00元,,,,,,,,,\n"
        "支出：2笔 98.50元,,,,,,,,,\n"
        "交易时间,交易类型,交易对方,商品,收/支,金额(元),支付方式,当前状态,交易单号,备注\n"
        "2026-11-05 12:30:00,商户消费,示例咖啡馆,美式咖啡,支出,¥38.00,招商银行信用卡(2048),支付成功,WX202611050001,\n"
        "2026-11-08 18:10:00,商户消费,示例便利店,日用品,支出,¥60.50,示例银行储蓄卡(1024),支付成功,WX202611080002,\n"
        "2026-11-10 09:00:00,零钱充值,零钱充值,零钱充值,/,¥200.00,示例银行储蓄卡(1024),已存入零钱,WX202611100003,\n"
    )
    return text.encode("utf-8-sig")


def _sample_alipay_csv_gbk() -> bytes:
    text = (
        "支付宝交易明细(示例),,,,,,,,,\n"
        "起始时间：[2026-11-01 00:00:00] 终止时间：[2026-11-30 23:59:59],,,,,,,,,\n"
        "共2笔记录,,,,,,,,,\n"
        "收入：0笔 0.00元,,,,,,,,,\n"
        "支出：1笔 38.00元,,,,,,,,,\n"
        "交易时间,交易分类,交易对方,商品说明,收/支,金额,收/付款方式,交易状态,交易订单号,备注\n"
        "2026-11-05 12:31:00,餐饮美食,示例咖啡馆,拿铁咖啡,支出,38.00,招商银行信用卡(2048),交易成功,ALI202611050001,\n"
        "2026-11-06 10:00:00,退款,示例咖啡馆,退差价,不计收支,5.00,招商银行信用卡(2048),退款成功,ALI202611060002,\n"
        "2026-11-07 10:00:00,其他,示例关闭单,取消订单,支出,99.00,余额宝,交易关闭,ALI202611070003,\n"
    )
    return text.encode("gb18030")


def _sample_cmb_html() -> bytes:
    html = """
    <html><head><title>招商银行信用卡2026年11月电子账单</title></head><body>
    <div>招商银行信用卡电子账单 2026年11月</div>
    <div>账单周期：2026/10/15-2026/11/14 最后还款日：2026/12/03</div>
    <div>上期账单金额：0.00 本期应还金额：88.00</div>
    <table>
      <tr><th>交易日</th><th>记账日</th><th>交易摘要</th><th>人民币金额</th><th>卡号末四位</th></tr>
      <tr><td>11/05</td><td>11/06</td><td>支付宝-示例咖啡馆</td><td>38.00</td><td>2048</td></tr>
      <tr><td>11/09</td><td>11/10</td><td>示例书店</td><td>50.00</td><td>2048</td></tr>
    </table>
    </body></html>
    """
    return html.encode("utf-8")


class _StubVisionClient:
    def __init__(self, responses: list[dict]):
        self.responses = responses
        self.calls: list[str] = []

    def extract_bill_passwords(self, image_bytes: bytes, *, mime_type: str = "image/png", filename: str = "", timeout_seconds: int = 45):
        self.calls.append(filename)
        return list(self.responses)


def test_secret_vault_roundtrip_and_keyfile(tmp_path: Path):
    key_file = tmp_path / ".vault.key"
    v1 = SecretVault.from_settings(None, key_file=key_file)
    assert key_file.is_file()
    token = v1.encrypt_text("654321", aad="secret:account")
    assert "654321" not in token

    v2 = SecretVault.from_settings(None, key_file=key_file)
    assert v2.decrypt_text(token, aad="secret:account") == "654321"

    try:
        v2.decrypt_text(token, aad="secret:global")
        assert False, "AAD 不匹配应解密失败"
    except SecretVaultError:
        pass

    v3 = SecretVault.from_settings(generate_master_key())
    blob = v3.encrypt_bytes(b"hello-bill-envelope", aad="envelope:abc")
    assert v3.decrypt_bytes(blob, aad="envelope:abc") == b"hello-bill-envelope"


def test_decrypt_aes_zip_and_encrypted_pdf():
    zip_bytes = _make_aes_zip("微信支付账单_202611.csv", _sample_wechat_csv(), "889900")
    p = probe_encryption(zip_bytes, filename="微信支付账单_202611.zip")
    assert p.file_format == "zip"
    assert p.is_encrypted is True

    bad = decrypt_zip_bytes(zip_bytes, ["000000"])
    assert bad.ok is False

    ok = decrypt_zip_bytes(zip_bytes, ["000000", "889900"])
    assert ok.ok is True
    assert ok.matched_password == "889900"
    assert ok.inner_format == "csv"

    pdf_bytes = _make_encrypted_pdf("654321")
    pp = probe_encryption(pdf_bytes, filename="银行流水.pdf")
    assert pp.file_format == "pdf"
    assert pp.is_encrypted is True

    p_bad = decrypt_pdf_bytes(pdf_bytes, ["111111"])
    assert p_bad.ok is False
    p_ok = decrypt_pdf_bytes(pdf_bytes, ["654321"])
    assert p_ok.ok is True
    assert p_ok.matched_password == "654321"


def test_wechat_alipay_icbc_pdf_and_debit_pdf_parsers():
    w_batch = parse_wechat_rows(decode_csv_rows(_sample_wechat_csv()))
    w_recon = verify_wechat_batch(w_batch)
    assert w_recon.ok is True
    assert len(w_batch.transactions) == 3

    a_batch = parse_alipay_bytes(_sample_alipay_csv_gbk())
    a_recon = verify_alipay_batch(a_batch)
    assert a_recon.ok is True
    # 交易关闭行应被过滤，保留消费 + 退款 2 笔
    assert len(a_batch.transactions) == 2
    assert any(t.tx_kind == "refund" and t.amount_yuan == 5.0 and t.direction == "expense" for t in a_batch.transactions)

    # 储蓄卡 PDF（倒序输入自动翻转并逐笔余额链核平）
    debit_text = "招商银行交易流水明细\n卡号：6225****1024\n"
    debit_tables = (
        (
            ("交易日期", "交易摘要", "对手户名", "交易金额", "账户余额"),
            ("2026-11-10", "财付通充值", "微信零钱", "-200.00", "1739.50"),
            ("2026-11-08", "财付通-示例便利店", "财付通", "-60.50", "1939.50"),
            ("2026-11-01", "工资代发", "示例科技公司", "+2000.00", "2000.00"),
        ),
    )
    d_batch, d_recon = parse_debit_pdf(debit_text, debit_tables, filename="招行储蓄卡_202611.pdf")
    assert d_recon.ok is True
    assert d_batch.account_key == "debit:cmb:1024"
    assert d_batch.opening_balance_yuan == 0.0
    assert d_batch.closing_balance_yuan == 1739.50

    # 余额篡改应被 L0 拦截
    bad_tables = (
        (
            ("交易日期", "交易摘要", "对手户名", "交易金额", "账户余额"),
            ("2026-11-01", "工资代发", "示例科技公司", "+2000.00", "2000.00"),
            ("2026-11-08", "消费", "示例商店", "-60.50", "1900.00"),
        ),
    )
    _, bad_recon = parse_debit_pdf(debit_text, bad_tables, filename="招行储蓄卡_异常.pdf")
    assert bad_recon.ok is False

    # 工行信用卡 PDF 解析（0 额度溢缴款存入 + 消费核平）
    icbc_text = (
        "中国工商银行牡丹卡对账单 2026年11月\n"
        "账单周期：2026/10/20-2026/11/19 最后还款日：2026/12/14\n"
        "上期账单余额：0.00 本期应还款额：0.00\n"
    )
    icbc_tables = (
        (
            ("卡号后四位", "交易日", "记账日", "交易类型", "商户名称/摘要", "记账金额/币种"),
            ("4096", "2026-11-02", "2026-11-02", "存入", "溢缴款转入", "100.00(存入)"),
            ("4096", "2026-11-03", "2026-11-04", "消费", "示例云服务", "100.00(支出)"),
        ),
    )
    assert is_icbc_credit_pdf(icbc_text) is True
    i_batch, i_recon = parse_icbc_pdf_statement(icbc_text, icbc_tables, filename="工行账单_202611.pdf")
    assert i_recon.ok is True
    assert i_batch.channel == "icbc_credit"
    assert len(i_batch.transactions) == 2


def test_unified_pipeline_unlock_vlm_plan_a_dedup_and_manual_migration(tmp_path: Path):
    """端到端验收：
    1. 上传加密微信 ZIP（未填密码）-> needs_password 留档；
    2. 粘贴/上传密码截图 -> VLM 提密自动解锁入账并写信封快照（免密重解析）；
    3. 先导招行信用卡（含支付宝-示例咖啡馆 38.00）并手工改类目与备注；
    4. 再批量混传加密支付宝 ZIP + 密码截图并勾选存密码簿 -> 方案 A 自动以支付宝为主记录、排除招行代扣重复，
       且无损迁移手工分类与备注到支付宝主记录，总额不翻倍！
    """
    db_path = tmp_path / "ledger.db"
    stmt_dir = tmp_path / "statements"
    settings = Settings(
        data_root=DEMO_ROOT,
        demo=False,
        state_db=tmp_path / "state.db",
        web_dist=None,
        ledger_db=db_path,
        statement_dir=stmt_dir,
        vault_master_key="unit-test-master-key-not-real",
    )
    led = connect(db_path)
    stub_vlm = _StubVisionClient(
        [
            {"value": "112233", "source_hint": "wechat", "bank_hint": "", "reason": "微信解压码", "confidence": 0.99},
            {"value": "445566", "source_hint": "alipay", "bank_hint": "", "reason": "支付宝解压码", "confidence": 0.98},
        ]
    )
    pipeline = BillPipeline(
        settings=settings,
        ledger_provider=lambda: led,
        vision_client_factory=lambda: stub_vlm,
    )

    try:
        # Step 1: 未提供密码上传加密微信 ZIP -> 挂起 needs_password
        wx_zip = _make_aes_zip("微信支付账单_202611.csv", _sample_wechat_csv(), "112233")
        r1 = pipeline.ingest_file(wx_zip, filename="微信支付账单_202611.zip")
        assert r1["status"] == "needs_password"
        doc_id = r1["document_id"]
        assert doc_id is not None

        # Step 2: 用密码截图解锁（走 VLM）
        r2 = pipeline.unlock_document(doc_id, password_image=("wx_pwd.png", "image/png", b"\x89PNG\r\n\x1a\nfake"))
        assert r2["status"] == "imported"
        assert r2["unlock_method"] == "vlm_screenshot"
        assert r2["rows_new"] == 3

        # 验证信封快照免密重解析
        r2_rep = pipeline.reparse_document(doc_id)
        assert r2_rep["status"] == "imported"

        # Step 3: 导入招行信用卡账单，并给「示例咖啡馆 38.00」写人工修订
        r3 = pipeline.ingest_file(_sample_cmb_html(), filename="招行_202611.html")
        assert r3["status"] == "imported"
        cmb_coffee = led.q1("SELECT id FROM transactions WHERE platform='cmb_credit' AND counterparty LIKE '%示例咖啡馆%'")
        assert cmb_coffee is not None
        led._ensure_category_locked("社交娱乐", "expense")
        led.patch(int(cmb_coffee["id"]), category="社交娱乐", note="老友小聚", confirmed=1)

        # Step 4: 批量混传「加密支付宝 ZIP + 密码截图」并勾选保存常用密码
        ali_zip = _make_aes_zip("alipay_record_202611.csv", _sample_alipay_csv_gbk(), "445566")
        batch_res = pipeline.ingest_batch_upload(
            files=[
                ("支付宝账单_202611.zip", "application/zip", ali_zip),
                ("ali_pwd.png", "image/png", b"\x89PNG\r\n\x1a\nfake2"),
            ],
            save_secret=True,
            secret_label="测试支付宝常用密码",
        )
        assert batch_res["imported_count"] == 1
        assert batch_res["extracted_password_count"] == 2

        # 核验方案 A：支付宝示例咖啡馆保留为主支出，招行同笔标 excluded + dedup_of，且人工修订已无损迁移！
        cmb_after = led.get(int(cmb_coffee["id"]))
        assert cmb_after is not None
        assert cmb_after["direction"] == "excluded"
        assert cmb_after["status"] == "duplicate"

        ali_coffee = led.q1("SELECT id FROM transactions WHERE platform='alipay' AND amount = -38.0")
        assert ali_coffee is not None
        ali_detail = led.get(int(ali_coffee["id"]))
        assert ali_detail is not None
        assert ali_detail["direction"] == "expense"
        assert ali_detail["category"] == "社交娱乐"
        assert ali_detail["note"] == "老友小聚"

        # 核验密码簿脱敏（不含明文与密文）
        secs = led.list_secrets()
        assert len(secs) == 1
        assert "445566" not in json.dumps(secs, ensure_ascii=False)
        assert "ciphertext_b64" not in secs[0]
    finally:
        led.conn.close()


def test_debit_balance_chain_preserves_excluded_dedup_rows():
    """储蓄卡代扣被微信消重标 excluded 后，仍须参与该储蓄卡余额链连续性校验。"""
    rows = [
        {"id": 1, "platform": "bank_debit", "account_key": "debit:cmb:1024", "tx_time": "2026-11-01 09:00:00", "amount": 2000.0, "balance": 2000.0, "direction": "income"},
        {"id": 2, "platform": "bank_debit", "account_key": "debit:cmb:1024", "tx_time": "2026-11-08 18:10:00", "amount": -60.5, "balance": 1939.5, "direction": "excluded"},
        {"id": 3, "platform": "bank_debit", "account_key": "debit:cmb:1024", "tx_time": "2026-11-10 09:00:00", "amount": -200.0, "balance": 1739.5, "direction": "transfer"},
    ]
    findings = verify_account_balance_chains(rows)
    assert len(findings) == 1
    assert findings[0]["level"] == "ok"
    assert "1,739.50" in findings[0]["message"]


def test_demo_bill_center_api_endpoints():
    app = create_app(Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None))
    client = TestClient(app)

    r_bills = client.get("/api/v1/ledger/bills")
    assert r_bills.status_code == 200
    body = r_bills.json()
    assert body["pendingUnlockCount"] >= 1
    assert len(body["accounts"]) >= 4
    locked_id = body["pendingUnlock"][0]["id"]

    # 演示模式解锁待解锁加密 PDF
    r_unlock = client.post(f"/api/v1/ledger/bills/{locked_id}/unlock", data={"password": "demo-password"})
    assert r_unlock.status_code == 200
    assert r_unlock.json()["status"] == "imported"

    # 新增与删除加密密码簿条目，验证永不回显明文
    r_sec = client.post(
        "/api/v1/ledger/secrets",
        json={"scope": "global", "label": "示例通用查询密码", "password": "secret-demo-value", "hint": "演示"},
    )
    assert r_sec.status_code == 201
    sec_id = r_sec.json()["id"]
    assert "secret-demo-value" not in r_sec.text

    r_list = client.get("/api/v1/ledger/secrets")
    assert r_list.status_code == 200
    assert "secret-demo-value" not in r_list.text

    r_del = client.delete(f"/api/v1/ledger/secrets/{sec_id}")
    assert r_del.status_code == 204


def test_cmb_debit_alert_parsing_and_pipeline_ingest(tmp_path: Path):
    from email.message import EmailMessage

    from lifehub.bill_pipeline import BillPipeline
    from lifehub.core.billing.registry import parse_bill_payload

    def _build_alert(body: str, date_hdr: str = "Wed, 23 Dec 2026 20:30:00 +0800") -> bytes:
        msg = EmailMessage()
        msg["From"] = "95555@message.cmbchina.com"
        msg["To"] = "user@example.com"
        msg["Subject"] = "一卡通账户变动通知"
        msg["Date"] = date_hdr
        msg.set_content(body, subtype="html", charset="utf-8")
        return msg.as_bytes()

    # 1. 微信零钱充值（识别为内部划转）
    topup_eml = _build_alert("您账户3333于12月23日20:23在财付通-微信支付-微信零钱充值账户快捷支付0.50元，余额1234.50")
    batch, recon = parse_bill_payload(file_format="eml", raw_bytes=topup_eml, filename="topup.eml")
    assert batch.channel == "bank_debit"
    assert batch.account_key == "debit:cmb:3333"
    assert batch.opening_balance_yuan == 1235.0
    assert batch.closing_balance_yuan == 1234.5
    assert recon.ok is True
    assert recon.diff_yuan == 0.0
    tx = batch.transactions[0]
    assert tx.tx_time == "2026-12-23 20:23:00"
    assert tx.amount_yuan == -0.5
    assert tx.direction == "transfer"
    assert tx.pay_channel == "微信支付"
    assert tx.counterparty == "微信零钱充值账户"

    # 2. 普通消费与跨年年份推断（2027-01-01 收到 12月31日 通知）
    cross_year_eml = _build_alert(
        "您账户3333于12月31日23:59在示例便利店快捷支付12.30元，余额1222.20",
        date_hdr="Fri, 01 Jan 2027 00:01:00 +0800",
    )
    b2, r2 = parse_bill_payload(file_format="eml", raw_bytes=cross_year_eml, filename="exp.eml")
    assert r2.ok is True
    assert b2.transactions[0].tx_time == "2026-12-31 23:59:00"
    assert b2.transactions[0].direction == "expense"
    assert b2.transactions[0].amount_yuan == -12.3

    # 3. 写入真实 SQLite 账本验证幂等
    db_path = tmp_path / "ledger.db"
    led = connect(db_path)
    try:
        settings = Settings(
            data_root=DEMO_ROOT,
            demo=False,
            state_db=tmp_path / "state.db",
            web_dist=None,
            ledger_db=db_path,
            statement_dir=tmp_path / "statements",
            radar_scheduler_enabled=False,
            statement_sync_scheduler_enabled=False,
        )
        pipe = BillPipeline(settings=settings, ledger_provider=lambda: led)
        res1 = pipe.ingest_file(topup_eml, filename="mail_1.eml", source_type="mail_imap", require_recognized=True)
        assert res1["status"] == "imported"
        assert res1["rows_new"] == 1
        res_dup = pipe.ingest_file(topup_eml, filename="mail_1.eml", source_type="mail_imap", require_recognized=True)
        assert res_dup["status"] == "duplicate"
        res2 = pipe.ingest_file(cross_year_eml, filename="mail_2.eml", source_type="mail_imap", require_recognized=True)
        assert res2["status"] == "imported"
        assert res2["rows_new"] == 1
    finally:
        led.conn.close()


def test_cmb_credit_daily_butler_parsing_and_no_supersede(tmp_path: Path):
    from email.message import EmailMessage

    from lifehub.bill_pipeline import BillPipeline
    from lifehub.core.billing.registry import parse_bill_payload
    from lifehub.core.statements import detect_bank, parse_eml_bytes

    def _build_daily(date_str: str, rows_html: str, *, forwarded: bool = True) -> bytes:
        hdr = (
            "<div>发件人：招商银行信用卡 &lt;ccsvc@message.cmbchina.com&gt;<br>主题：每日信用管家</div>"
            if forwarded
            else ""
        )
        html = f"""
        <html><body>
          {hdr}
          <div>尊敬的客户，截至昨日最后一笔交易，您的额度和积分信息如下：</div>
          <table><tr><td>可用额度 ￥10,000.00</td><td>积分余额 100</td></tr></table>
          <div>{date_str}&nbsp;您的消费明细如下：</div>
          <table>{rows_html}</table>
        </body></html>
        """
        msg = EmailMessage()
        msg["From"] = "my-primary@example.invalid" if forwarded else "ccsvc@message.cmbchina.com"
        msg["To"] = "ledger@example.invalid"
        msg["Subject"] = "转发：每日信用管家" if forwarded else "每日信用管家"
        msg["Date"] = "Thu, 24 Dec 2026 22:00:00 +0800"
        msg.set_content(html, subtype="html", charset="utf-8")
        return msg.as_bytes()

    day1_rows = """
      <tr><td>10:15:30</td></tr><tr><td>CNY&nbsp;42.50</td></tr><tr><td>尾号8888&nbsp;消费&nbsp;京东支付-示例工具店</td></tr>
      <tr><td>12:20:00</td></tr><tr><td>CNY&nbsp;88.00</td></tr><tr><td>尾号8888&nbsp;消费&nbsp;支付宝-示例餐饮店</td></tr>
      <tr><td>15:05:10</td></tr><tr><td>CNY&nbsp;15.00</td></tr><tr><td>尾号8888&nbsp;消费&nbsp;财付通-示例便利店</td></tr>
      <tr><td>18:00:00</td></tr><tr><td>USD&nbsp;9.99</td></tr><tr><td>尾号8888&nbsp;消费&nbsp;DEMO CLOUD INC</td></tr>
    """
    day2_rows = """
      <tr><td>09:30:00</td></tr><tr><td>CNY&nbsp;20.00</td></tr><tr><td>尾号8888&nbsp;退款&nbsp;支付宝-示例餐饮店</td></tr>
      <tr><td>14:00:00</td></tr><tr><td>CNY&nbsp;500.00</td></tr><tr><td>尾号8888&nbsp;还款&nbsp;掌上生活还款</td></tr>
    """
    eml1 = _build_daily("2026/12/23", day1_rows, forwarded=True)
    eml2 = _build_daily("2026/12/24", day2_rows, forwarded=False)

    # 不应被月度信用卡对账单检测器误捕获
    assert detect_bank(parse_eml_bytes(eml1)) is None

    b1, r1 = parse_bill_payload(file_format="eml", raw_bytes=eml1, filename="d1.eml")
    assert b1.channel == "cmb_credit"
    assert b1.bill_period == "2026-12-23"
    assert r1.ok is True
    assert len(b1.transactions) == 4
    assert b1.transactions[0].pay_channel == "京东支付"
    assert b1.transactions[0].amount_yuan == -42.5
    assert b1.transactions[1].pay_channel == "支付宝"
    assert b1.transactions[2].pay_channel == "微信支付"
    assert b1.transactions[3].orig_currency == "USD"
    assert b1.transactions[3].orig_amount == 9.99
    assert b1.transactions[3].amount_yuan == 0.0

    # 连续两天入库，互不 superseded，且不污染月度 bill_statements 表
    db_path = tmp_path / "ledger.db"
    led = connect(db_path)
    try:
        settings = Settings(
            data_root=DEMO_ROOT,
            demo=False,
            state_db=tmp_path / "state.db",
            web_dist=None,
            ledger_db=db_path,
            statement_dir=tmp_path / "statements",
            radar_scheduler_enabled=False,
            statement_sync_scheduler_enabled=False,
        )
        pipe = BillPipeline(settings=settings, ledger_provider=lambda: led)
        res1 = pipe.ingest_file(eml1, filename="mail_1.eml", source_type="mail_imap", require_recognized=True)
        res2 = pipe.ingest_file(eml2, filename="mail_2.eml", source_type="mail_imap", require_recognized=True)
        assert res1["status"] == "imported" and res1["rows_new"] == 4
        assert res2["status"] == "imported" and res2["rows_new"] == 2
        docs = led.list_bill_documents(limit=10)
        assert [d["status"] for d in docs] == ["imported", "imported"]
        assert led.list_statements(limit=10) == []
        # 同日重复邮件严格幂等
        res_dup = pipe.ingest_file(eml1, filename="mail_1.eml", source_type="mail_imap", require_recognized=True)
        assert res_dup["status"] == "duplicate"
    finally:
        led.conn.close()
