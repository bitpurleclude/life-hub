# -*- coding: utf-8 -*-
"""银行信用卡对账单自动同步模块全链路测试（全部使用纯编造脱敏样例）。"""
from __future__ import annotations

import email
import zipfile
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

from fastapi.testclient import TestClient

from lifehub.api.main import create_app
from lifehub.cli import main as cli_main
from lifehub.core.radar import SHANGHAI_TZ
from lifehub.core.statements import (
    clean_merchant,
    detect_bank,
    parse_eml_bytes,
    parse_html_bytes,
    parse_statement_document,
)
from lifehub.ledger import connect
from lifehub.ledger_import import import_from_archive
from lifehub.mail_fetcher import FetchBatch, FetchedEmail
from lifehub.settings import DEMO_ROOT, Settings
from lifehub.statement_sync import StatementSyncRunner, StatementSyncScheduler


def _build_cmb_html(
    *,
    cycle: str = "2026/11/15 - 2026/12/14",
    due_date: str = "2027/01/03",
    prev_bal: str = "1,000.00",
    new_charges: str = "276.50",
    stmt_total: str = "276.50",
    extra_rows: str = "",
) -> str:
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>招商银行信用卡2026年12月电子账单</title></head>
<body>
  <h2>招商银行信用卡电子账单</h2>
  <table>
    <tr><td>账单周期</td><td>{cycle}</td></tr>
    <tr><td>最后还款日</td><td>{due_date}</td></tr>
    <tr><td>上期账单金额</td><td>¥{prev_bal}</td></tr>
    <tr><td>本期账单金额</td><td>¥{new_charges}</td></tr>
    <tr><td>本期应还金额</td><td>¥{stmt_total}</td></tr>
    <tr><td>最低还款额</td><td>¥27.65</td></tr>
  </table>
  <table>
    <tr><th>交易日</th><th>记账日</th><th>交易摘要</th><th>人民币金额</th><th>卡号末四位</th><th>交易地金额</th></tr>
    <tr><td colspan="6">还款</td></tr>
    <tr><td>11/20</td><td>11/20</td><td>掌上生活还款</td><td>-1,000.00</td><td>8888</td><td>-1,000.00</td></tr>
    <tr><td colspan="6">消费</td></tr>
    <tr><td>11/22</td><td>11/23</td><td>财付通-示例星巴克咖啡</td><td>35.00</td><td>8888</td><td>35.00</td></tr>
    <tr><td>11/25</td><td>11/25</td><td>支付宝-示例地铁出行</td><td>4.00</td><td>8888</td><td>4.00</td></tr>
    <tr><td>11/25</td><td>11/25</td><td>支付宝-示例地铁出行</td><td>4.00</td><td>8888</td><td>4.00</td></tr>
    <tr><td>12/01</td><td>12/02</td><td>示例云服务订阅</td><td>145.50</td><td>8888</td><td>19.99(USD)</td></tr>
    <tr><td>12/05</td><td>12/06</td><td>支付宝-示例超市购物</td><td>120.00</td><td>8888</td><td>120.00</td></tr>
    {extra_rows}
    <tr><td colspan="6">退款</td></tr>
    <tr><td>12/08</td><td>12/09</td><td>支付宝-示例超市购物退款</td><td>-32.00</td><td>8888</td><td>-32.00</td></tr>
  </table>
</body></html>"""


def _build_icbc_zero_limit_html() -> str:
    return """<!DOCTYPE html>
<html><head><meta charset="gb18030"><title>中国工商银行牡丹卡2026年12月电子对账单</title></head>
<body>
  <h2>中国工商银行牡丹卡对账单</h2>
  <table>
    <tr><td>账单周期</td><td>2026-11-20 至 2026-12-19</td></tr>
    <tr><td>到期还款日</td><td>2027-01-13</td></tr>
    <tr><td>上期账单余额</td><td>0.00</td></tr>
    <tr><td>本期应还款额</td><td>-20.00</td></tr>
  </table>
  <table>
    <tr><th>卡号后四位</th><th>交易日</th><th>记账日</th><th>交易类型</th><th>商户名称</th><th>交易金额/币种</th><th>记账金额/币种</th></tr>
    <tr><td>6666</td><td>2026-11-21</td><td>2026-11-21</td><td>溢缴款存入</td><td>手机银行转入</td><td>200.00/CNY</td><td>200.00(存入)</td></tr>
    <tr><td>6666</td><td>2026-11-25</td><td>2026-11-26</td><td>消费</td><td>示例海外软件服务</td><td>25.00 USD</td><td>180.00(支出)</td></tr>
  </table>
</body></html>"""


def _make_eml(
    *,
    subject: str,
    sender: str,
    html_body: str,
    charset: str = "utf-8",
    message_id: str = "<msg-demo-1@example.invalid>",
    pdf_bytes: bytes | None = None,
) -> bytes:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = "ledger-box@example.invalid"
    msg["Date"] = "Tue, 15 Dec 2026 08:15:00 +0800"
    msg["Message-ID"] = message_id
    if html_body:
        msg.add_alternative(html_body, subtype="html", charset=charset)
    else:
        msg.set_content("请查看附件中的电子对账单。")
    if pdf_bytes is not None:
        msg.add_attachment(pdf_bytes, maintype="application", subtype="pdf", filename="statement.pdf")
    return msg.as_bytes()


def _make_nested_forwarded_eml(inner_eml_bytes: bytes) -> bytes:
    outer = EmailMessage()
    outer["Subject"] = "Fw: 转发银行账单"
    outer["From"] = "my-primary@example.invalid"
    outer["To"] = "ledger-box@example.invalid"
    outer["Message-ID"] = "<outer-fwd@example.invalid>"
    outer.set_content("自动转发原邮件")
    inner_msg = email.message_from_bytes(inner_eml_bytes)
    outer.add_attachment(inner_msg)
    return outer.as_bytes()


def _make_minimal_archive_xlsx(path: Path) -> None:
    """构造一个最小合法 统一收支报表_*.xlsx（用于测试双源共存，全部编造）。"""
    wb = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets>'
        '<sheet name="支出明细" sheetId="1" r:id="rId1"/>'
        '<sheet name="收入明细" sheetId="2" r:id="rId2"/>'
        '<sheet name="划转与还款" sheetId="3" r:id="rId3"/>'
        '<sheet name="银行流水全明细" sheetId="4" r:id="rId4"/>'
        '</sheets></workbook>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet3.xml"/>'
        '<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet4.xml"/>'
        '</Relationships>'
    )

    def _sheet(rows: list[list[str]]) -> str:
        body = []
        for r_idx, row in enumerate(rows, start=1):
            cells = []
            for c_idx, val in enumerate(row):
                col = chr(ord("A") + c_idx)
                cells.append(f'<c r="{col}{r_idx}" t="inlineStr"><is><t>{val}</t></is></c>')
            body.append(f'<row r="{r_idx}">{"".join(cells)}</row>')
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData>{"".join(body)}</sheetData></worksheet>'
        )

    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/workbook.xml", wb)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            _sheet([
                ["日期", "来源", "类目", "对方", "说明", "金额"],
                ["2026-10-05", "支付宝", "餐饮美食", "示例快餐", "午饭", "28.00"],
                ["2026-11-22", "微信支付", "咖啡饮品", "示例星巴克咖啡", "拿铁", "35.00"],
            ]),
        )
        zf.writestr(
            "xl/worksheets/sheet2.xml",
            _sheet([
                ["日期", "来源", "类目", "对方", "说明", "金额"],
                ["2026-10-10", "示例储蓄银行", "工资收入", "示例公司", "工资", "8000.00"],
            ]),
        )
        zf.writestr(
            "xl/worksheets/sheet3.xml",
            _sheet([
                ["日期", "来源", "类目", "对方", "说明", "金额"],
                ["2026-11-20", "示例储蓄银行", "信用卡还款", "招行信用卡", "还招行信用卡", "-1000.00"],
            ]),
        )
        zf.writestr(
            "xl/worksheets/sheet4.xml",
            _sheet([
                ["日期", "摘要", "对方", "金额", "余额"],
                ["2026-10-10", "工资", "示例公司", "8000.00", "18000.00"],
                ["2026-11-20", "还招行信用卡", "招行信用卡", "-1000.00", "17000.00"],
            ]),
        )


def test_clean_merchant_strips_payment_gateways():
    assert clean_merchant("支付宝-美团外卖") == ("支付宝", "美团外卖")
    assert clean_merchant("财付通-示例星巴克咖啡") == ("微信支付", "示例星巴克咖啡")
    assert clean_merchant("微信支付-盒马鲜生") == ("微信支付", "盒马鲜生")
    assert clean_merchant("美团支付-美团单车") == ("美团支付", "美团单车")
    assert clean_merchant("山姆会员商店") == ("直刷", "山姆会员商店")


def test_cmb_parse_forwarded_and_cross_year_reconcile():
    # 1. 转发邮件（From 改写为主邮箱，主题带 Fw:）也能准确识别并 0.00 核平
    eml = _make_eml(
        subject="Fw: 招商银行信用卡2026年12月电子账单",
        sender="my-primary@example.invalid",
        html_body=_build_cmb_html(),
    )
    doc = parse_eml_bytes(eml)
    assert detect_bank(doc) == "cmb_credit"
    stmt, recon = parse_statement_document(doc)
    assert stmt.bank_code == "cmb_credit"
    assert stmt.bill_period == "2026-12"
    assert stmt.cycle_start == "2026-11-15"
    assert stmt.cycle_end == "2026-12-14"
    assert stmt.due_date == "2027-01-03"
    assert len(stmt.transactions) == 7
    assert recon.ok is True
    assert recon.diff_yuan == 0.0

    # 外币字段保留，人民币记账金额为负支出
    usd_tx = next(t for t in stmt.transactions if t.orig_currency == "USD")
    assert usd_tx.orig_amount == 19.99
    assert usd_tx.amount_yuan == -145.50

    # 2. 跨年周期（2026/12/15 - 2027/01/14）日期年份精确推断
    cross_html = _build_cmb_html(
        cycle="2026/12/15 - 2027/01/14",
        due_date="2027/02/02",
        prev_bal="0.00",
        new_charges="80.00",
        stmt_total="80.00",
    )
    # 替换明细为跨年两笔
    cross_html = """<!DOCTYPE html><html><body>
      <h2>招商银行信用卡电子账单</h2>
      <table>
        <tr><td>账单周期</td><td>2026/12/15 - 2027/01/14</td></tr>
        <tr><td>上期账单金额</td><td>0.00</td></tr>
        <tr><td>本期应还金额</td><td>80.00</td></tr>
      </table>
      <table>
        <tr><th>交易日</th><th>记账日</th><th>交易摘要</th><th>人民币金额</th><th>卡号末四位</th><th>交易地金额</th></tr>
        <tr><td colspan="6">消费</td></tr>
        <tr><td>12/28</td><td>12/29</td><td>支付宝-跨年晚餐</td><td>50.00</td><td>8888</td><td>50.00</td></tr>
        <tr><td>01/05</td><td>01/06</td><td>财付通-元旦咖啡</td><td>30.00</td><td>8888</td><td>30.00</td></tr>
      </table></body></html>"""
    c_stmt, c_recon = parse_statement_document(parse_html_bytes(cross_html.encode("utf-8")))
    assert c_recon.ok is True
    assert [t.tx_date for t in c_stmt.transactions] == ["2026-12-28", "2027-01-05"]
    assert [t.posted_date for t in c_stmt.transactions] == ["2026-12-29", "2027-01-06"]

    # 3. 嵌套 message/rfc822 转发同样可解包
    nested = _make_nested_forwarded_eml(eml)
    n_doc = parse_eml_bytes(nested)
    n_stmt, n_recon = parse_statement_document(n_doc)
    assert n_recon.ok is True
    assert n_stmt.bill_period == "2026-12"


def test_icbc_zero_limit_gb18030_and_pdf_fallback(tmp_path: Path):
    # 1. GB18030 编码 + 0 额度溢缴款存入 + 外币支出
    eml_gb = _make_eml(
        subject="转发: 中国工商银行牡丹卡对账单",
        sender="my-primary@example.invalid",
        html_body=_build_icbc_zero_limit_html(),
        charset="gb18030",
        message_id="<icbc-gb-1@example.invalid>",
    )
    doc = parse_eml_bytes(eml_gb)
    assert detect_bank(doc) == "icbc_credit"
    stmt, recon = parse_statement_document(doc)
    assert recon.ok is True
    assert recon.diff_yuan == 0.0
    assert stmt.transactions[0].tx_kind == "deposit"
    assert stmt.transactions[0].amount_yuan == 200.00
    assert stmt.transactions[1].tx_kind == "expense"
    assert stmt.transactions[1].amount_yuan == -180.00
    assert stmt.transactions[1].orig_currency == "USD"
    assert stmt.transactions[1].orig_amount == 25.00

    # 2. 工行仅含 PDF 附件时：安全落盘原件并记录 parse_failed，不写脏流水
    led = connect(tmp_path / "ledger.db")
    settings = Settings(data_root=DEMO_ROOT, demo=False, state_db=None, web_dist=None, ledger_db=tmp_path / "ledger.db", statement_dir=tmp_path / "statements")
    runner = StatementSyncRunner(settings=settings, ledger_provider=lambda: led)
    pdf_eml = _make_eml(
        subject="中国工商银行牡丹卡2026年12月电子对账单",
        sender="webmaster@icbc.com.cn",
        html_body="",
        pdf_bytes=b"%PDF-1.4 fake encrypted content",
        message_id="<icbc-pdf-1@example.invalid>",
    )
    res = runner.ingest_bytes(pdf_eml, trigger="upload")
    assert res["status"] == "parse_failed"
    assert "PDF" in res["message"]
    st = led.get_statement(res["statement_id"])
    assert st is not None and st["status"] == "parse_failed"
    assert Path(st["eml_path"]).is_file()
    assert led.q1("SELECT COUNT(*) AS n FROM transactions")["n"] == 0
    led.conn.close()


def test_reconcile_mismatch_blocks_dirty_writes(tmp_path: Path):
    led = connect(tmp_path / "ledger.db")
    settings = Settings(data_root=DEMO_ROOT, demo=False, state_db=None, web_dist=None, ledger_db=tmp_path / "ledger.db", statement_dir=tmp_path / "statements")
    runner = StatementSyncRunner(settings=settings, ledger_provider=lambda: led)

    bad_eml = _make_eml(
        subject="招商银行信用卡2026年12月电子账单",
        sender="ccsvc@message.cmbchina.com",
        html_body=_build_cmb_html(stmt_total="999.99"),
    )
    res = runner.ingest_bytes(bad_eml, trigger="upload")
    assert res["status"] == "reconcile_mismatch"
    assert abs(res["reconcile_diff_yuan"]) > 1.0
    assert led.q1("SELECT COUNT(*) AS n FROM transactions")["n"] == 0
    assert led.list_statements()[0]["status"] == "reconcile_mismatch"
    led.conn.close()


def test_ingest_rules_links_dedup_supersede_and_dual_source_archive_coexistence(tmp_path: Path):
    db_path = tmp_path / "ledger.db"
    xlsx_path = tmp_path / "统一收支报表_20261001-20261130.xlsx"
    _make_minimal_archive_xlsx(xlsx_path)

    # 1. 先导入历史归档报表（包含 11/20 储蓄卡还招行 1000 元）
    imp1 = import_from_archive(db_path, xlsx_path)
    assert imp1["recon_ok"] is True

    led = connect(db_path)
    led.add_rule(platform="any", scope="counterparty", pattern="示例星巴克", category="咖啡饮品", priority=10)

    settings = Settings(data_root=DEMO_ROOT, demo=False, state_db=None, web_dist=None, ledger_db=db_path, statement_dir=tmp_path / "statements")
    runner = StatementSyncRunner(settings=settings, ledger_provider=lambda: led)

    # 2. 导入招行 2026-12 账单
    cmb_eml = _make_eml(
        subject="Fw: 招商银行信用卡2026年12月电子账单",
        sender="my-primary@example.invalid",
        html_body=_build_cmb_html(),
    )
    res = runner.ingest_bytes(cmb_eml, trigger="upload")
    assert res["status"] == "imported"
    assert res["rows_inserted"] == 7
    assert res["rows_deduped"] == 1  # 11/22 星巴克与 wechat 跨源去重

    # 验证：两笔同日同额 4.00 地铁都被保留
    metro_txs = led.q("SELECT * FROM transactions WHERE platform='cmb_credit' AND amount=-4.0")
    assert len(metro_txs) == 2

    # 验证：还款自动与储蓄卡 -1000 建立了 repay_of 关联
    repay_links = led.q("SELECT * FROM tx_links WHERE kind='repay_of'")
    assert len(repay_links) == 1

    # 验证：退款 +32.00 与原消费 -120.00 建立了 refund_of 关联，且退款方向为 expense 冲减支出（不虚增收入）
    refund_links = led.q("SELECT * FROM tx_links WHERE kind='refund_of'")
    assert len(refund_links) == 1
    refund_tx = led.q1("SELECT * FROM transactions WHERE platform='cmb_credit' AND amount=32.0")
    assert refund_tx["direction"] == "expense"

    # 验证：重复导入同一封邮件完全幂等
    dup_res = runner.ingest_bytes(cmb_eml, trigger="upload")
    assert dup_res["status"] == "duplicate"

    # 3. 人工修改其中一笔招行交易的分类，然后重导归档报表，验证双源共存不丢账单、不丢人工修订！
    sub_tx = led.q1("SELECT id FROM transactions WHERE platform='cmb_credit' AND amount=-145.5")
    led.patch(sub_tx["id"], category="咖啡饮品", note="人工测试备注", confirmed=1)
    led.conn.close()

    imp2 = import_from_archive(db_path, xlsx_path)
    assert imp2["recon_ok"] is True
    assert imp2["unclaimed_edits"] == 0

    led2 = connect(db_path)
    assert len(led2.list_statements()) == 1
    assert len(led2.q("SELECT * FROM transactions WHERE source='mail_statement'")) == 7
    sub_after = led2.get(led2.q1("SELECT id FROM transactions WHERE platform='cmb_credit' AND amount=-145.5")["id"])
    assert sub_after["category"] == "咖啡饮品"
    assert sub_after["note"] == "人工测试备注"
    assert sub_after["manually_confirmed"] is True

    # 4. 模拟银行补发同周期修订账单，验证旧账单标 superseded 且人工修订自动继承
    revised_eml = _make_eml(
        subject="招商银行信用卡2026年12月电子账单(修订)",
        sender="ccsvc@message.cmbchina.com",
        html_body=_build_cmb_html(
            new_charges="286.50",
            stmt_total="286.50",
            extra_rows="<tr><td>12/10</td><td>12/10</td><td>支付宝-示例补录文具</td><td>10.00</td><td>8888</td><td>10.00</td></tr>",
        ),
        message_id="<msg-demo-2@example.invalid>",
    )
    runner2 = StatementSyncRunner(settings=settings, ledger_provider=lambda: led2)
    rev_res = runner2.ingest_bytes(revised_eml, trigger="upload")
    assert rev_res["status"] == "imported"
    stmts = led2.list_statements()
    assert [s["status"] for s in stmts] == ["imported", "superseded"]
    assert len(led2.q("SELECT * FROM transactions WHERE source='mail_statement'")) == 8
    sub_rev = led2.get(led2.q1("SELECT id FROM transactions WHERE platform='cmb_credit' AND amount=-145.5")["id"])
    assert sub_rev["category"] == "咖啡饮品"
    assert sub_rev["note"] == "人工测试备注"
    led2.conn.close()


def test_imap_sync_runner_and_scheduler(tmp_path: Path):
    db_path = tmp_path / "ledger.db"
    led = connect(db_path)
    settings = Settings(
        data_root=DEMO_ROOT,
        demo=False,
        state_db=None,
        web_dist=None,
        ledger_db=db_path,
        statement_dir=tmp_path / "statements",
        mail_imap_host="imap.example.invalid",
        mail_imap_user="box@example.invalid",
        mail_imap_password="app-password",
        statement_sync_hours="09:00,21:00",
    )
    cmb_eml = _make_eml(
        subject="Fw: 招商银行信用卡2026年12月电子账单",
        sender="my-primary@example.invalid",
        html_body=_build_cmb_html(),
    )
    noise_eml = _make_eml(
        subject="广告推广通知",
        sender="promo@example.invalid",
        html_body="<html><body>促销活动</body></html>",
        message_id="<noise-1@example.invalid>",
    )

    class _FakeFetcher:
        def __init__(self) -> None:
            self.calls = 0

        def fetch_new(self, *, last_uid: int = 0, known_uidvalidity: int | None = None) -> FetchBatch:
            self.calls += 1
            if last_uid >= 12:
                return FetchBatch(uidvalidity=999, last_uid=last_uid, emails=())
            return FetchBatch(
                uidvalidity=999,
                last_uid=12,
                emails=(FetchedEmail(uid=11, raw_bytes=noise_eml), FetchedEmail(uid=12, raw_bytes=cmb_eml)),
            )

    fake = _FakeFetcher()
    runner = StatementSyncRunner(settings=settings, ledger_provider=lambda: led, fetcher_factory=lambda: fake)
    sched = StatementSyncScheduler(settings=settings, runner=runner)

    # 08:30 未到首个巡检点 09:00，不触发
    assert sched.tick_once(now=datetime(2026, 12, 18, 8, 30, tzinfo=SHANGHAI_TZ)) is False
    # 09:05 到达巡检点，触发拉取并写入游标和日志
    assert sched.tick_once(now=datetime(2026, 12, 18, 9, 5, tzinfo=SHANGHAI_TZ)) is True
    assert fake.calls == 1
    assert led.get_sync_state(runner.mailbox_key)["last_uid"] == 12
    runs = led.list_sync_runs()
    assert len(runs) == 1 and runs[0]["statements_new"] == 1 and runs[0]["emails_scanned"] == 2

    # 同一时段 10:00 不重复触发
    assert sched.tick_once(now=datetime(2026, 12, 18, 10, 0, tzinfo=SHANGHAI_TZ)) is False
    led.conn.close()


def test_api_endpoints_and_cli_dry_run(tmp_path: Path):
    # 1. 演示模式接口
    demo_app = create_app(Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None))
    demo_client = TestClient(demo_app)
    r = demo_client.get("/api/v1/ledger/statements")
    assert r.status_code == 200
    body = r.json()
    assert len(body["items"]) == 2
    assert {x["bankCode"] for x in body["items"]} == {"cmb_credit", "icbc_credit"}

    # 2. 真实模式上传 + 重解析 + 非账单拒绝
    db_path = tmp_path / "real.db"
    connect(db_path).conn.close()
    real_app = create_app(
        Settings(
            data_root=DEMO_ROOT,
            demo=False,
            state_db=tmp_path / "state.db",
            web_dist=None,
            ledger_db=db_path,
            statement_dir=tmp_path / "statements",
            radar_scheduler_enabled=False,
            statement_sync_scheduler_enabled=False,
        )
    )
    client = TestClient(real_app)
    cmb_eml = _make_eml(
        subject="招商银行信用卡2026年12月电子账单",
        sender="ccsvc@message.cmbchina.com",
        html_body=_build_cmb_html(),
    )
    up = client.post(
        "/api/v1/ledger/statements/upload",
        files={"file": ("cmb_202612.eml", cmb_eml, "message/rfc822")},
    )
    assert up.status_code == 200
    up_json = up.json()
    assert up_json["status"] == "imported"
    assert up_json["rowsInserted"] == 7
    sid = up_json["statementId"]

    rep = client.post(f"/api/v1/ledger/statements/{sid}/reparse")
    assert rep.status_code == 200
    assert rep.json()["status"] == "imported"

    bad = client.post(
        "/api/v1/ledger/statements/upload",
        files={"file": ("hello.html", b"<html><body>not a statement</body></html>", "text/html")},
    )
    assert bad.status_code == 422

    # 3. CLI dry-run
    eml_file = tmp_path / "sample_cmb.eml"
    eml_file.write_bytes(cmb_eml)
    rc = cli_main(["sync-statements", "--eml", str(eml_file), "--dry-run"])
    assert rc == 0


def test_icbc_multicurrency_balance_statement_and_fx_conversion():
    html = """
    <html><body>
      <table>
        <tr><td>信用卡对账单</td></tr>
        <tr><td>尊敬的示例客户,您好!</td></tr>
        <tr><td>贷记卡到期还款日</td></tr>
        <tr><td>2027年1月10日</td></tr>
        <tr><td>账单周期 2026年11月23日—2026年12月22日</td><td>对账单生成日 2026年12月22日</td></tr>
        <tr><td>本期交易汇总</td></tr>
        <tr><td>卡号后四位</td><td>上期余额</td><td>本期收入</td><td>本期支出</td><td>本期余额</td></tr>
        <tr><td>---人民币(本位币)---</td></tr>
        <tr><td>2222</td><td>10.00/RMB</td><td>200.00/RMB</td><td>150.00/RMB</td><td>60.00/RMB</td></tr>
        <tr><td>合计</td><td>10.00/RMB</td><td>200.00/RMB</td><td>150.00/RMB</td><td>60.00/RMB</td></tr>
        <tr><td>---美元---</td></tr>
        <tr><td>2222</td><td>5.00/USD</td><td>20.00/USD</td><td>10.00/USD</td><td>15.00/USD</td></tr>
        <tr><td>合计</td><td>5.00/USD</td><td>20.00/USD</td><td>10.00/USD</td><td>15.00/USD</td></tr>
        <tr><td>---欧元---</td></tr>
        <tr><td>2222</td><td>1.00/EUR</td><td>0.00/EUR</td><td>0.00/EUR</td><td>1.00/EUR</td></tr>
        <tr><td>合计</td><td>1.00/EUR</td><td>0.00/EUR</td><td>0.00/EUR</td><td>1.00/EUR</td></tr>
        <tr><td>人民币(本位币) 交易明细</td></tr>
        <tr><td>卡号后四位</td><td>交易日</td><td>记账日</td><td>交易类型</td><td>商户名称/城市</td><td>交易金额/币种</td><td>记账金额/币种</td></tr>
        <tr><td>---主卡明细---</td></tr>
        <tr><td>1111</td><td>2026-11-30</td><td>2026-11-30</td><td>他行汇入</td><td>示例支行</td><td>200.00/RMB</td><td>200.00/RMB(存入)</td></tr>
        <tr><td>2222</td><td>2026-11-30</td><td>2026-11-30</td><td>个人购汇</td><td>手机银行</td><td>150.00/RMB</td><td>150.00/RMB(支出)</td></tr>
        <tr><td>外币交易明细</td></tr>
        <tr><td>卡号后四位</td><td>交易日</td><td>记账日</td><td>交易类型</td><td>商户名称/城市</td><td>交易金额/币种</td><td>记账金额/币种</td></tr>
        <tr><td>---主卡明细---</td></tr>
        <tr><td>美元</td></tr>
        <tr><td>2222</td><td>2026-11-30</td><td>2026-11-30</td><td>个人购汇</td><td>手机银行</td><td>20.00/USD</td><td>20.00/USD(存入)</td></tr>
        <tr><td>2222</td><td>2026-11-30</td><td>2026-11-30</td><td>境外消费</td><td>ACME CLOUD SERVICE</td><td>10.00/USD</td><td>10.00/USD(支出)</td></tr>
      </table>
    </body></html>
    """
    eml = _make_eml(
        subject="中国工商银行客户对账单(ICBC Peony Card Bank Statement)",
        sender="webmaster@icbc.com.cn",
        html_body=html,
    )
    doc = parse_eml_bytes(eml)
    stmt, recon = parse_statement_document(doc)
    assert stmt.bank_code == "icbc_credit"
    assert stmt.bill_period == "2026-12"
    assert stmt.due_date == "2027-01-10"
    assert stmt.statement_total_yuan == -60.0
    assert recon.ok is True
    assert recon.diff_yuan == 0.0
    assert len(stmt.transactions) == 4

    by_desc = {(t.orig_currency, t.summary): t for t in stmt.transactions}
    assert by_desc[("CNY", "他行汇入")].tx_kind == "deposit"
    assert by_desc[("CNY", "他行汇入")].amount_yuan == 200.0
    assert by_desc[("CNY", "个人购汇")].tx_kind == "transfer"
    assert by_desc[("CNY", "个人购汇")].amount_yuan == -150.0
    assert by_desc[("USD", "个人购汇")].tx_kind == "transfer"
    assert by_desc[("USD", "个人购汇")].amount_yuan == 150.0
    fx_exp = by_desc[("USD", "境外消费")]
    assert fx_exp.tx_kind == "expense"
    assert fx_exp.orig_amount == 10.0
    assert fx_exp.amount_yuan == -75.0  # 同日真实购汇汇率 150 / 20 = 7.50
    assert fx_exp.raw_row["fx_rate_source"] == "same_day_exchange"
