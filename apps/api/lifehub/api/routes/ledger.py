# -*- coding: utf-8 -*-
"""收支接口：总览、全景、月度、明细、待确认、划转、导入、规则。

真实模式下账本并入之前，除了这里标注的以外全部返回 501（见 deps.ledger）。
"""
from __future__ import annotations

import json
import re
from calendar import monthrange
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile
from starlette.concurrency import run_in_threadpool

from lifehub.api import deps
from lifehub.api.common import ApiError, ledger_not_connected, not_found, q
from lifehub.api.ledger_manager import FileExistsConflictError, InvalidUploadError
from lifehub.api.schemas import (
    AaCandidateOut, AaCandidateQuery, AaCandidatesOut, AaOffsetCreate,
    AccountCreate, AccountListOut, AccountOut, AccountPatch, BillCenterOut, BillDocumentOut, BillSecretCreate,
    BillSecretListOut, BillSecretOut, BillStatementOut, BillUploadItemOut, BillUploadResultOut, CalendarDayOut,
    CalendarMonthOut, CalendarOut, CalendarQuery, CategoryListOut, CategoryOut, DayOut, DayQuery, GroupOut,
    ImportHistoryOut, ImportRunOut, ImportsOut, InboxFileOut, LedgerOverviewOut, MailSyncRunOut, MailSyncStateOut,
    MonthGroupOut, MonthOut, PanoramaOut, PanoramaQuery, PendingOut, ReconFindingOut, ReconOut, ReportFileOut,
    RuleCreate, RuleListOut, RuleOut, RulePatch, StatementActionOut, StatementsOut, StatementSyncResultOut,
    StoredFilesOut, TotalsOut, TransactionListOut, TransactionOut, TransactionPatch, TransactionQuery, TransfersOut,
)
from lifehub.bill_pipeline import BillPipeline, BillPipelineError
from lifehub.core.aa_offset import compute_aa_net_expense
from lifehub.core.finance import mom_ratio, round_fen, savings_rate
from lifehub.ledger import EFF_DIRECTION, EFF_EXPENSE_YUAN, PLATFORM_LABELS, PENDING_SQL, SCOPE_LABELS, Ledger
from lifehub.ledger_demo import build_demo_panorama, demo_panorama_day
from lifehub.settings import Settings
from lifehub.statement_sync import StatementSyncError, StatementSyncRunner

router = APIRouter(prefix="/ledger", tags=["ledger"])
CAPABILITIES_DEMO = {"excel_report": True, "review_pack": True, "render_pdf": False, "ai_review_apply": False}
CAPABILITIES_REAL = {"excel_report": False, "review_pack": False, "render_pdf": False, "ai_review_apply": False}
CAPABILITIES = CAPABILITIES_DEMO


def _tx(led: Ledger, tx_id: int) -> dict:
    row = led.get(tx_id)
    if row is None:
        raise not_found(f"交易 #{tx_id}")
    return TransactionOut(**row)


def _group(rows: list[dict], label_of: dict | None = None) -> list[GroupOut]:
    total = sum(r["amt"] for r in rows) or 1.0
    label_of = label_of or {}
    return [GroupOut(key=r["k"] or "未分类", label=label_of.get(r["k"], r["k"] or "未分类"), count=r["n"],
                     amount_yuan=round_fen(r["amt"]), ratio=r["amt"] / total) for r in rows]


def _month(day: str) -> str:
    return day[:7]


def _month_groups(
    led: Ledger,
    col: str,
    labels: dict,
    like: str,
    prev_month: str,
    spend: float,
    *,
    exclude_trips: bool = False,
) -> list[MonthGroupOut]:
    """本月的分组，带 上月同组金额 与 环比。"""
    prev_rows = {
        r["k"]: r["amt"]
        for r in led.by(col, "AND t.tx_time LIKE ?", (f"{prev_month}-%",), exclude_trips=exclude_trips)
    }
    out = []
    for r in led.by(col, "AND t.tx_time LIKE ?", (like,), exclude_trips=exclude_trips):
        key = r["k"] or "未分类"
        p = prev_rows.get(r["k"])
        out.append(MonthGroupOut(key=key, label=labels.get(r["k"], key), count=r["n"], amount_yuan=round_fen(r["amt"]),
                                 ratio=r["amt"] / spend if spend else 0,
                                 prev_amount_yuan=None if p is None else round_fen(p),
                                 mom_ratio=mom_ratio(r["amt"], p)))
    return out


def _prev_month(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


# ================================================================ 读
@router.get("/overview", response_model=LedgerOverviewOut, summary="总览：核心数字、分类汇总、逐月收支（支持 excludeTrips 切换日常稳态口径）")
def overview(excludeTrips: bool = False, led: Ledger = Depends(deps.ledger)):
    months = led.months()
    totals = led.totals(exclude_trips=excludeTrips)
    trip_exp, trip_cnt = led.trip_expense_stats()
    bank = led.q("SELECT balance FROM transactions WHERE platform='bank' AND balance IS NOT NULL ORDER BY tx_time, id")
    spend = float(totals["spend"])
    income = float(totals["income"])
    return LedgerOverviewOut(
        from_month=months[0] if months else None, to_month=months[-1] if months else None,
        totals=TotalsOut(
            spend_yuan=round_fen(spend),
            income_yuan=round_fen(income),
            net_yuan=round_fen(income - spend),
            savings_rate=savings_rate(income, spend),
            transfer_out_yuan=round_fen(totals["transfer_out"]),
            transfer_in_yuan=round_fen(totals["transfer_in"]),
            balance_opening_yuan=bank[0]["balance"] if bank else None,
            balance_closing_yuan=bank[-1]["balance"] if bank else None,
        ),
        by_platform=_group(led.by("platform", exclude_trips=excludeTrips), PLATFORM_LABELS),
        by_category=_group(led.by("category", exclude_trips=excludeTrips)),
        monthly=[dict(month=r["k"], income_yuan=round_fen(r["income"]), expense_yuan=round_fen(r["expense"]),
                      net_yuan=round_fen(r["income"] - r["expense"]), tx_count=r["n"])
                 for r in led.flow("month", exclude_trips=excludeTrips)],
        pending_count=led.pending_count(),
        exclude_trips=excludeTrips,
        excluded_trip_expense_yuan=trip_exp,
        excluded_trip_count=trip_cnt,
    )


@router.get("/calendar", response_model=CalendarOut, summary="全景：某一年的逐月汇总；给了 month 再带该月逐日汇总")
def calendar(query: q(CalendarQuery), led: Ledger = Depends(deps.ledger)):
    year, month = query.year, query.month
    years = sorted({int(m[:4]) for m in led.months()})
    if year not in years and years:
        raise ApiError(404, "not_found", f"{year} 年没有账目", {"available_years": years})
    by_m = {r["k"]: r for r in led.flow("month", "AND t.tx_time LIKE ?", (f"{year}-%",))}
    days = []
    if month is not None:
        first, length = date(year, month, 1), monthrange(year, month)[1]
        by_d = {r["k"]: r for r in led.flow("day", "AND t.tx_time LIKE ?", (f"{year}-{month:02d}-%",))}
        for i in range(length):
            d = (first + timedelta(days=i)).isoformat()
            r = by_d.get(d)
            days.append(CalendarDayOut(date=d, expense_yuan=round_fen(r["expense"]) if r else 0.0,
                                       income_yuan=round_fen(r["income"]) if r else 0.0, tx_count=r["n"] if r else 0))
    return CalendarOut(
        year=year, available_years=years,
        months=[CalendarMonthOut(month=f"{year}-{m:02d}", expense_yuan=round_fen(by_m.get(f"{year}-{m:02d}", {}).get("expense", 0)),
                                 income_yuan=round_fen(by_m.get(f"{year}-{m:02d}", {}).get("income", 0)),
                                 tx_count=by_m.get(f"{year}-{m:02d}", {}).get("n", 0)) for m in range(1, 13)],
        days=days,
    )


@router.get("/panorama", response_model=PanoramaOut, summary="年月全景：全部年份的年→月→日三层聚合（支持 demo=true 多年虚构预览）")
def panorama(query: q(PanoramaQuery), led: Ledger | None = Depends(deps.ledger_optional)):
    if query.demo:
        return PanoramaOut(**build_demo_panorama())
    if led is None:
        raise ledger_not_connected()
    return PanoramaOut(**led.panorama())


@router.get("/days/{day}", response_model=DayOut, summary="某一天的逐笔花销（demo=true 返回多年全景演示明细）")
def day(day: str, query: q(DayQuery), led: Ledger | None = Depends(deps.ledger_optional)):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise ApiError(422, "validation_failed", "日期格式应为 YYYY-MM-DD")
    if query.demo:
        return DayOut(**demo_panorama_day(day))
    if led is None:
        raise ledger_not_connected()
    rows = led.day_items(day)
    expense = sum(
        compute_aa_net_expense(r["amount_yuan"], r.get("aa_offset_yuan", 0.0))
        for r in rows
        if r["direction"] == "expense"
    )
    income = sum(r["amount_yuan"] for r in rows if r["direction"] == "income")
    return DayOut(date=day, expense_yuan=round_fen(expense), income_yuan=round_fen(income), tx_count=len(rows),
                  items=[TransactionOut(**r) for r in rows])


@router.get("/months/{month}", response_model=MonthOut, summary="月度：单月收支、环比、分类与平台构成（与总控台统一采用迟发工资归月口径，支持 excludeTrips）")
def month_detail(month: str, excludeTrips: bool = False, led: Ledger = Depends(deps.ledger)):
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        raise ApiError(422, "validation_failed", "月份格式应为 YYYY-MM")
    months = led.months()
    if month not in months:
        raise ApiError(404, "not_found", f"{month} 没有账目", {"available_months": months})
    prev_month, like = _prev_month(month), f"{month}-%"
    # 统一采用迟发工资归月口径（不截断半月、不丢弃入职前月份），使总控台/买车/月度三处同月口径一致
    aligned = {
        r["k"]: r
        for r in led.aligned_monthly_flow(
            limit=None,
            drop_incomplete_tail=False,
            trim_before_first_salary=False,
            exclude_trips=excludeTrips,
        )
    }
    trip_exp, trip_cnt = led.trip_expense_stats("AND t.tx_time LIKE ?", (like,))
    cur_raw = aligned.get(month, {"income": 0.0, "expense": 0.0})
    prev_raw = aligned.get(prev_month, {"income": 0.0, "expense": 0.0})
    cur_income = float(cur_raw["income"])
    cur_expense = float(cur_raw["expense"])
    prev_income = float(prev_raw["income"])
    prev_expense = float(prev_raw["expense"])
    trip_where = "AND tr.id IS NULL" if excludeTrips else ""
    top = led.scoped(
        f"{EFF_DIRECTION}='expense' AND t.tx_time LIKE ? {trip_where}",
        (like,),
        order=f"{EFF_EXPENSE_YUAN} DESC, t.id DESC",
        limit=5,
    )
    return MonthOut(
        month=month, available_months=months,
        expense_yuan=round_fen(cur_expense),
        income_yuan=round_fen(cur_income),
        net_yuan=round_fen(cur_income - cur_expense),
        savings_rate=savings_rate(cur_income, cur_expense),
        prev_expense_yuan=round_fen(prev_expense),
        prev_income_yuan=round_fen(prev_income),
        expense_mom_ratio=mom_ratio(cur_expense, prev_expense),
        income_mom_ratio=mom_ratio(cur_income, prev_income),
        by_category=_month_groups(led, "category", {None: "未分类"}, like, prev_month, cur_expense, exclude_trips=excludeTrips),
        by_platform=_month_groups(led, "platform", PLATFORM_LABELS, like, prev_month, cur_expense, exclude_trips=excludeTrips),
        top_expenses=[TransactionOut(**r) for r in top],
        exclude_trips=excludeTrips,
        excluded_trip_expense_yuan=trip_exp,
        excluded_trip_count=trip_cnt,
    )


@router.get("/transactions", response_model=TransactionListOut, summary="明细：分页、筛选、搜索")
def transactions(query: q(TransactionQuery), led: Ledger = Depends(deps.ledger)):
    for name, value in (("month", query.month), ("date", query.date)):
        if value and not re.fullmatch(r"\d{4}-\d{2}(-\d{2})?" if name == "date" else r"\d{4}-\d{2}", value):
            raise ApiError(422, "validation_failed", f"{name} 格式不对")
    return TransactionListOut(**led.transactions(
        month=query.month, platform=query.platform, category=query.category, direction=query.direction,
        status=query.status, q=query.q, date=query.date, page=query.page, page_size=query.page_size,
        account_key=query.account_key, document_id=query.document_id))


@router.get("/transactions/{tx_id}", response_model=TransactionOut, summary="单笔详情：含原始字段与关系网")
def transaction(tx_id: int, led: Ledger = Depends(deps.ledger)):
    return _tx(led, tx_id)


@router.get("/pending", response_model=PendingOut, summary="待确认清单")
def pending(led: Ledger = Depends(deps.ledger)):
    rows = led.scoped(PENDING_SQL, order="t.tx_time, t.id")
    return PendingOut(count=len(rows), items=[TransactionOut(**r) for r in rows])


@router.get("/transfers", response_model=TransfersOut, summary="划转与还款：不计收支")
def transfers(led: Ledger = Depends(deps.ledger)):
    rows = led.scoped(f"{EFF_DIRECTION}='transfer'", order="t.tx_time, t.id")
    return TransfersOut(count=len(rows), out_yuan=round(sum(-r["amount_yuan"] for r in rows if r["amount_yuan"] < 0), 2),
                        in_yuan=round(sum(r["amount_yuan"] for r in rows if r["amount_yuan"] > 0), 2),
                        items=[TransactionOut(**r) for r in rows])


def _rule_out(r: dict) -> RuleOut:
    return RuleOut(
        id=r["id"], platform=r["platform"], platform_label=PLATFORM_LABELS.get(r["platform"], "任意平台"),
        scope=r["scope"], scope_label=SCOPE_LABELS.get(r["scope"], r["scope"]),
        pattern=r["pattern"], category=r["category"], note=r["note"] or "", amount_yuan=r["amount"], date=r["date"],
        priority=r["priority"], enabled=bool(r["enabled"]), builtin=bool(r["builtin"]),
    )


@router.get("/rules", response_model=RuleListOut, summary="分类规则")
def rules(led: Ledger = Depends(deps.ledger)):
    return RuleListOut(items=[_rule_out(r) for r in led.rules()])


@router.get("/categories", response_model=CategoryListOut, summary="类目表")
def categories(led: Ledger = Depends(deps.ledger)):
    return CategoryListOut(items=[CategoryOut(name=c["name"], kind=c["kind"], star=bool(c["star"]),
                                              display_order=c["display_order"], note=c["note"] or "") for c in led.categories()])


@router.get("/imports", response_model=ImportsOut, summary="导入页：待处理文件、勾稽报告、导入历史、可下载文件")
def imports(led: Ledger = Depends(deps.ledger), s: Settings = Depends(deps.settings)):
    info = led.imports_info()
    last = info["last_recon"]
    return ImportsOut(
        inbox=[InboxFileOut(name=f["name"], size_bytes=f["size_bytes"], platform=f["platform"],
                            platform_label=PLATFORM_LABELS.get(f["platform"], f["platform"]), status=f["status"]) for f in info["inbox"]],
        last_recon=ReconOut(ts=last["ts"], ok=last["ok"],
                            findings=[ReconFindingOut(level=x["level"], code=x["code"], message=x["message"]) for x in last["findings"]]) if last else None,
        history=[ImportHistoryOut(id=h["id"], ts=h["ts"], platform=h["platform"],
                                  platform_label=PLATFORM_LABELS.get(h["platform"], h["platform"]), name=h["orig_name"],
                                  rows_new=h["rows_new"], rows_dup=h["rows_dup"], status=h["status"], message=h["message"] or "")
                 for h in info["history"]],
        files=[ReportFileOut(name=f["name"], size_bytes=f["size_bytes"], kind=f["kind"], demo=bool(f.get("demo"))) for f in info["files"]],
        capabilities=dict(CAPABILITIES_DEMO if s.demo else CAPABILITIES_REAL),
    )


# ================================================================ 写
def _edit(led: Ledger, tx_id: int, body: TransactionPatch, confirmed: int | None = None) -> TransactionOut:
    try:
        row = led.patch(tx_id, category=body.category, note=body.note,
                        confirmed=confirmed if confirmed is not None else (None if body.confirmed is None else int(body.confirmed)),
                        duplicate_of=body.duplicate_of, clear_dup=body.clear_dup)
    except ValueError as exc:
        raise ApiError(400, "invalid_change", str(exc))
    if row is None:
        raise not_found(f"交易 #{tx_id}")
    return TransactionOut(**row)


@router.patch("/transactions/{tx_id}", response_model=TransactionOut, summary="改一笔：只允许改分类、备注、确认、重复标记")
def edit_transaction(tx_id: int, body: TransactionPatch, led: Ledger = Depends(deps.ledger)):
    return _edit(led, tx_id, body)


@router.post("/transactions/{tx_id}/confirm", response_model=TransactionOut, summary="确认一笔的归类")
def confirm_transaction(tx_id: int, led: Ledger = Depends(deps.ledger)):
    return _edit(led, tx_id, TransactionPatch(), confirmed=1)


@router.get(
    "/transactions/{tx_id}/aa-candidates",
    response_model=AaCandidatesOut,
    summary="查询某笔支出主单的 AA 回款智能推荐候选（群收款/熟人转账）",
)
def aa_candidates(tx_id: int, query: q(AaCandidateQuery), led: Ledger = Depends(deps.ledger)):
    res = led.aa_candidates(tx_id, window_days=query.window_days, q=query.q)
    if res is None:
        raise not_found(f"交易 #{tx_id}")
    return AaCandidatesOut(
        parent=TransactionOut(**res["parent"]),
        window_days=res["window_days"],
        items=[
            AaCandidateOut(
                tx=TransactionOut(**item["tx"]),
                score=item["score"],
                recommended=item["recommended"],
                reason=item["reason"],
                days_diff=item["days_diff"],
                already_linked=item["already_linked"],
                linked_to_other_id=item["linked_to_other_id"],
            )
            for item in res["items"]
        ],
    )


@router.post(
    "/transactions/{tx_id}/aa-offsets",
    response_model=TransactionOut,
    summary="批量将多笔微信群收款/熟人转账绑定为某笔支出主单的 AA 回款冲抵",
)
def add_aa_offsets(tx_id: int, body: AaOffsetCreate, led: Ledger = Depends(deps.ledger)):
    try:
        row = led.add_aa_offsets(tx_id, body.child_ids, note=body.note)
    except ValueError as exc:
        raise ApiError(400, "invalid_aa_offset", str(exc))
    if row is None:
        raise not_found(f"交易 #{tx_id}")
    return TransactionOut(**row)


@router.delete(
    "/transactions/{tx_id}/aa-offsets/{child_id}",
    response_model=TransactionOut,
    summary="解除某笔 AA 回款与支出主单的冲抵关系",
)
def remove_aa_offset(tx_id: int, child_id: int, led: Ledger = Depends(deps.ledger)):
    row = led.remove_aa_offset(tx_id, child_id)
    if row is None:
        raise not_found(f"交易 #{tx_id}")
    return TransactionOut(**row)


def _guess_platform(name: str) -> str:
    low = name.lower()
    for key, words in (("bank", ("银行", "bank", ".pdf")), ("jd", ("京东", "jd")), ("meituan", ("美团", "meituan")),
                       ("wechat", ("微信", "wechat"))):
        if any(w in low for w in words):
            return key
    return "alipay"


@router.post("/imports", response_model=StoredFilesOut, summary="上传账单到待处理区（单次最多 20 个，单个不超过 50MB）")
async def upload(
    files: Annotated[list[UploadFile], File()],
    led: Ledger = Depends(deps.ledger),
    mgr=Depends(deps.ledger_manager),
):
    if len(files) > 20:
        raise ApiError(413, "too_many_files", f"单次最多上传 20 个文件（当前提交了 {len(files)} 个）")
    stored = []
    for f in files:
        data = await f.read(50 * 1024 * 1024 + 1)
        if len(data) > 50 * 1024 * 1024:
            raise ApiError(413, "file_too_large", f"{f.filename} 超过 50MB")
        plat = _guess_platform(f.filename or "")
        if mgr is not None:
            try:
                item = await run_in_threadpool(mgr.add_uploaded_file, f.filename or "未命名", data, plat)
            except FileExistsConflictError as exc:
                raise ApiError(409, "file_already_exists", str(exc))
            except InvalidUploadError as exc:
                raise ApiError(422, "invalid_upload", str(exc))
        else:
            item = await run_in_threadpool(led.demo_upload, f.filename or "未命名", len(data), plat)
        stored.append(InboxFileOut(name=item["name"], size_bytes=item["size_bytes"], platform=item["platform"],
                                   platform_label=PLATFORM_LABELS.get(item["platform"], item["platform"]), status=item["status"]))
    return StoredFilesOut(stored=stored)


@router.post("/imports/run", response_model=ImportRunOut, summary="开始导入：真实模式下免重启热重导最新归档报表；演示模式执行演示导入")
def run_import(led: Ledger = Depends(deps.ledger), mgr=Depends(deps.ledger_manager)):
    try:
        if mgr is not None:
            return ImportRunOut(**mgr.sync_from_archive(force=True))
        return ImportRunOut(**led.demo_run_import())
    except ValueError as exc:
        raise ApiError(400, "inbox_empty", str(exc))


@router.post("/recon", response_model=ReconOut, summary="重新全渠道勾稽（方案 A 双向消重 + 分账户余额核平 + 资金闭环）")
def recon(led: Ledger = Depends(deps.ledger), s: Settings = Depends(deps.settings)):
    last = led.demo_recon() if s.demo else led.run_full_reconcile()
    return ReconOut(ts=last["ts"], ok=last["ok"],
                    findings=[ReconFindingOut(level=x["level"], code=x["code"], message=x["message"]) for x in last["findings"]])


@router.post("/reports/{kind}", response_model=ReportFileOut, summary="生成 Excel 报表（excel）或 AI 复核包（review-pack）")
def report(kind: str, led: Ledger = Depends(deps.ledger), s: Settings = Depends(deps.settings)):
    if kind not in {"excel", "review-pack"}:
        raise not_found(f"生成动作 {kind}")
    if not s.demo:
        raise ApiError(501, "not_implemented", "真实模式下不支持站内生成报表或复核包，请从上游消费核算导出归档")
    return ReportFileOut(**led.demo_report("review_pack" if kind == "review-pack" else "excel"))


@router.post("/rules", response_model=RuleOut, status_code=201, summary="新增分类规则")
def add_rule(body: RuleCreate, led: Ledger = Depends(deps.ledger)):
    try:
        r = led.add_rule(platform=body.platform, scope=body.scope, pattern=body.pattern, category=body.category, note=body.note,
                         amount=body.amount_yuan, date=body.date, priority=body.priority)
    except ValueError as exc:
        raise ApiError(400, "invalid_rule", str(exc))
    return _rule_out(r)


@router.patch("/rules/{rule_id}", response_model=RuleOut, summary="停用或启用规则")
def toggle_rule(rule_id: int, body: RulePatch, led: Ledger = Depends(deps.ledger)):
    r = led.set_rule(rule_id, enabled=body.enabled)
    if r is None:
        raise not_found(f"规则 #{rule_id}")
    return _rule_out(r)


@router.delete("/rules/{rule_id}", status_code=204, summary="删除规则（内置规则不能删，只能停用）")
def delete_rule(rule_id: int, led: Ledger = Depends(deps.ledger)):
    if not led.delete_rule(rule_id):
        raise ApiError(400, "rule_not_deletable", f"规则 #{rule_id} 不存在，或者是内置规则")


# ================================================================ 银行对账单自动同步
@router.get("/statements", response_model=StatementsOut, summary="银行信用卡对账单列表、同步游标与运行历史")
def list_statements(
    led: Ledger = Depends(deps.ledger),
    s: Settings = Depends(deps.settings),
    runner: StatementSyncRunner = Depends(deps.statement_runner),
):
    items = [
        BillStatementOut(
            id=r["id"],
            bank_code=r["bank_code"],
            bank_label=PLATFORM_LABELS.get(r["bank_code"], r["bank_code"]),
            bill_period=r["bill_period"],
            cycle_start=r.get("cycle_start"),
            cycle_end=r.get("cycle_end"),
            due_date=r.get("due_date"),
            currency=r.get("currency") or "CNY",
            prev_balance_yuan=r.get("prev_balance_yuan"),
            new_charges_yuan=r.get("new_charges_yuan"),
            payments_credits_yuan=r.get("payments_credits_yuan"),
            statement_total_yuan=r.get("statement_total_yuan"),
            parsed_net_yuan=r.get("parsed_net_yuan"),
            reconcile_diff_yuan=r.get("reconcile_diff_yuan"),
            tx_count=int(r.get("tx_count") or 0),
            status=r["status"],
            parser_version=r["parser_version"],
            email_subject=r.get("email_subject") or "",
            error_message=r.get("error_message") or "",
            imported_at=r["imported_at"],
        )
        for r in led.list_statements(limit=100)
    ]
    states = [
        MailSyncStateOut(
            mailbox_key=st["mailbox_key"],
            last_uid=int(st.get("last_uid") or 0),
            last_sync_at=st.get("last_sync_at"),
            last_status=st.get("last_status") or "idle",
            last_error=st.get("last_error") or "",
        )
        for st in led.list_sync_states()
    ]
    runs = [
        MailSyncRunOut(
            id=rn["id"],
            started_at=rn["started_at"],
            finished_at=rn.get("finished_at"),
            trigger=rn["trigger"],
            emails_scanned=int(rn.get("emails_scanned") or 0),
            statements_new=int(rn.get("statements_new") or 0),
            statements_failed=int(rn.get("statements_failed") or 0),
            tx_inserted=int(rn.get("tx_inserted") or 0),
            tx_deduped=int(rn.get("tx_deduped") or 0),
            status=rn["status"],
            summary=rn.get("summary") or "",
        )
        for rn in led.list_sync_runs(limit=20)
    ]
    return StatementsOut(
        configured=bool(runner.mail_configured),
        scheduler_enabled=bool(s.statement_sync_scheduler_enabled and not s.demo),
        sync_hours=s.statement_sync_hours,
        sync_states=states,
        recent_runs=runs,
        items=items,
    )


@router.post("/statements/sync", response_model=StatementSyncResultOut, summary="手动触发一次专用邮箱对账单拉取与入账")
def sync_statements(
    s: Settings = Depends(deps.settings),
    led: Ledger = Depends(deps.ledger),
    runner: StatementSyncRunner = Depends(deps.statement_runner),
):
    if s.demo:
        return StatementSyncResultOut(
            status="ok",
            emails_scanned=0,
            statements_new=0,
            statements_failed=0,
            tx_inserted=0,
            tx_deduped=0,
            summary="演示模式下不连接真实邮箱，当前展示为编造示例账单",
        )
    try:
        res = runner.sync_imap(trigger="manual")
    except StatementSyncError as exc:
        raise ApiError(400, "statement_sync_failed", str(exc))
    return StatementSyncResultOut(
        status=res["status"],
        emails_scanned=int(res.get("emails_scanned") or 0),
        statements_new=int(res.get("statements_new") or 0),
        statements_failed=int(res.get("statements_failed") or 0),
        tx_inserted=int(res.get("tx_inserted") or 0),
        tx_deduped=int(res.get("tx_deduped") or 0),
        summary=str(res.get("summary") or ""),
    )


@router.post("/statements/upload", response_model=StatementActionOut, summary="手工上传单封 .eml 或 .html 银行电子对账单并解析入账")
async def upload_statement(
    file: Annotated[UploadFile, File()],
    led: Ledger = Depends(deps.ledger),
    runner: StatementSyncRunner = Depends(deps.statement_runner),
):
    data = await file.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        raise ApiError(413, "file_too_large", f"{file.filename or '账单文件'} 超过 10MB 上限")
    if not data:
        raise ApiError(422, "invalid_upload", "上传的对账单文件为空")
    try:
        res = await run_in_threadpool(
            runner.ingest_bytes,
            data,
            filename=file.filename or "statement.eml",
            trigger="upload",
            require_bank=True,
        )
    except StatementSyncError as exc:
        raise ApiError(422, "invalid_statement", str(exc))
    return StatementActionOut(
        status=str(res.get("status") or "ok"),
        statement_id=res.get("statement_id"),
        bank_code=res.get("bank_code"),
        bill_period=res.get("bill_period"),
        rows_inserted=int(res.get("rows_inserted") or 0),
        rows_deduped=int(res.get("rows_deduped") or 0),
        reconcile_diff_yuan=res.get("reconcile_diff_yuan"),
        message=str(res.get("message") or ""),
    )


@router.post("/statements/{statement_id}/reparse", response_model=StatementActionOut, summary="从本地原件库无损重新解析已留档的某期对账单")
def reparse_statement(
    statement_id: int,
    s: Settings = Depends(deps.settings),
    led: Ledger = Depends(deps.ledger),
    runner: StatementSyncRunner = Depends(deps.statement_runner),
):
    if s.demo:
        row = led.get_statement(statement_id)
        if row is None:
            raise not_found(f"账单 #{statement_id}")
        return StatementActionOut(
            status="ok",
            statement_id=statement_id,
            bank_code=row["bank_code"],
            bill_period=row["bill_period"],
            rows_inserted=0,
            rows_deduped=0,
            reconcile_diff_yuan=row.get("reconcile_diff_yuan"),
            message="演示模式账单无需重新解析",
        )
    try:
        res = runner.reparse_statement(statement_id)
    except StatementSyncError as exc:
        if "不存在" in str(exc):
            raise not_found(f"账单 #{statement_id}")
        raise ApiError(400, "reparse_failed", str(exc))
    return StatementActionOut(
        status=str(res.get("status") or "ok"),
        statement_id=res.get("statement_id"),
        bank_code=res.get("bank_code"),
        bill_period=res.get("bill_period"),
        rows_inserted=int(res.get("rows_inserted") or 0),
        rows_deduped=int(res.get("rows_deduped") or 0),
        reconcile_diff_yuan=res.get("reconcile_diff_yuan"),
        message=str(res.get("message") or ""),
    )


# ================================================================ 全渠道统一账单中心（v2）
def _doc_out(r: dict) -> BillDocumentOut:
    ch = str(r.get("channel") or "unknown")
    return BillDocumentOut(
        id=int(r["id"]),
        source_type=str(r.get("source_type") or "web_upload"),
        channel=ch,
        channel_label=PLATFORM_LABELS.get(ch, ch),
        account_id=r.get("account_id"),
        account_key=str(r.get("account_key") or ""),
        orig_filename=str(r.get("orig_filename") or ""),
        file_format=str(r.get("file_format") or ""),
        is_encrypted=bool(r.get("is_encrypted")),
        unlock_method=str(r.get("unlock_method") or "none"),
        status=str(r.get("status") or "uploaded"),
        bill_period=str(r.get("bill_period") or ""),
        date_from=r.get("date_from"),
        date_to=r.get("date_to"),
        due_date=r.get("due_date"),
        currency=str(r.get("currency") or "CNY"),
        opening_balance_yuan=r.get("opening_balance_yuan"),
        closing_balance_yuan=r.get("closing_balance_yuan"),
        statement_total_yuan=r.get("statement_total_yuan"),
        parsed_net_yuan=r.get("parsed_net_yuan"),
        reconcile_diff_yuan=r.get("reconcile_diff_yuan"),
        rows_total=int(r.get("rows_total") or 0),
        rows_new=int(r.get("rows_new") or 0),
        rows_dup=int(r.get("rows_dup") or 0),
        rows_cross_deduped=int(r.get("rows_cross_deduped") or 0),
        parser_version=str(r.get("parser_version") or ""),
        email_subject=str(r.get("email_subject") or ""),
        error_message=str(r.get("error_message") or ""),
        imported_at=str(r.get("imported_at") or ""),
    )


@router.get("/bills", response_model=BillCenterOut, summary="统一账单中心：待解锁队列、全渠道账单台账、邮箱同步与勾稽状态")
def list_bills(
    led: Ledger = Depends(deps.ledger),
    s: Settings = Depends(deps.settings),
    pipeline: BillPipeline = Depends(deps.bill_pipeline),
):
    docs = [_doc_out(r) for r in led.list_bill_documents(limit=120)]
    pending_unlock = [d for d in docs if d.status == "needs_password"]
    accounts = [AccountOut(**a) for a in led.list_accounts()]
    states = [
        MailSyncStateOut(
            mailbox_key=st["mailbox_key"],
            last_uid=int(st.get("last_uid") or 0),
            last_sync_at=st.get("last_sync_at"),
            last_status=st.get("last_status") or "idle",
            last_error=st.get("last_error") or "",
        )
        for st in led.list_sync_states()
    ]
    runs = [
        MailSyncRunOut(
            id=rn["id"],
            started_at=rn["started_at"],
            finished_at=rn.get("finished_at"),
            trigger=rn["trigger"],
            emails_scanned=int(rn.get("emails_scanned") or 0),
            statements_new=int(rn.get("statements_new") or 0),
            statements_failed=int(rn.get("statements_failed") or 0),
            tx_inserted=int(rn.get("tx_inserted") or 0),
            tx_deduped=int(rn.get("tx_deduped") or 0),
            status=rn["status"],
            summary=rn.get("summary") or "",
        )
        for rn in led.list_sync_runs(limit=15)
    ]
    info = led.imports_info()
    last = info["last_recon"]
    last_recon = (
        ReconOut(
            ts=last["ts"],
            ok=last["ok"],
            findings=[ReconFindingOut(level=x["level"], code=x["code"], message=x["message"]) for x in last["findings"]],
        )
        if last
        else None
    )
    files = [
        ReportFileOut(name=f["name"], size_bytes=f["size_bytes"], kind=f["kind"], demo=bool(f.get("demo")))
        for f in info["files"]
    ]
    return BillCenterOut(
        mail_configured=bool(pipeline.mail_configured),
        vision_configured=bool(pipeline.vision_configured),
        scheduler_enabled=bool(s.statement_sync_scheduler_enabled and not s.demo),
        sync_hours=s.statement_sync_hours,
        pending_unlock_count=len(pending_unlock),
        pending_unlock=pending_unlock,
        documents=docs,
        accounts=accounts,
        sync_states=states,
        recent_runs=runs,
        last_recon=last_recon,
        files=files,
        capabilities=dict(CAPABILITIES_DEMO if s.demo else CAPABILITIES_REAL),
    )


@router.post("/bills/upload", response_model=BillUploadResultOut, summary="全渠道混合上传账单（支持 PDF/ZIP/XLSX/CSV/EML/HTML + 密码截图一次拖入）")
async def upload_bills(
    files: Annotated[list[UploadFile], File()],
    passwords_json: Annotated[str, Form()] = "{}",
    password_images: Annotated[list[UploadFile] | None, File()] = None,
    save_secret: Annotated[bool, Form()] = False,
    secret_label: Annotated[str, Form()] = "",
    led: Ledger = Depends(deps.ledger),
    pipeline: BillPipeline = Depends(deps.bill_pipeline),
):
    if len(files) > 25:
        raise ApiError(413, "too_many_files", f"单次最多上传 25 个文件（当前 {len(files)} 个）")
    try:
        pwds_raw = json.loads(passwords_json or "{}")
        passwords_map = {str(k): str(v) for k, v in pwds_raw.items() if v} if isinstance(pwds_raw, dict) else {}
    except json.JSONDecodeError:
        raise ApiError(422, "invalid_passwords_json", "passwords_json 必须为合法 JSON 对象")

    file_tuples: list[tuple[str, str, bytes]] = []
    for f in files:
        data = await f.read(50 * 1024 * 1024 + 1)
        if len(data) > 50 * 1024 * 1024:
            raise ApiError(413, "file_too_large", f"{f.filename or '文件'} 超过 50MB 上限")
        file_tuples.append((f.filename or "未命名", f.content_type or "", data))

    img_tuples: list[tuple[str, str, bytes]] = []
    for img in password_images or []:
        data = await img.read(10 * 1024 * 1024 + 1)
        if len(data) > 10 * 1024 * 1024:
            raise ApiError(413, "image_too_large", f"截图 {img.filename or '图片'} 超过 10MB 上限")
        if data:
            img_tuples.append((img.filename or "screenshot.png", img.content_type or "image/png", data))

    try:
        res = await run_in_threadpool(
            pipeline.ingest_batch_upload,
            files=file_tuples,
            passwords_map=passwords_map,
            password_images=img_tuples,
            save_secret=bool(save_secret),
            secret_label=secret_label,
        )
    except BillPipelineError as exc:
        raise ApiError(422, "bill_upload_failed", str(exc))
    return BillUploadResultOut(
        imported_count=res["imported_count"],
        needs_password_count=res["needs_password_count"],
        duplicate_count=res["duplicate_count"],
        failed_count=res["failed_count"],
        extracted_password_count=res["extracted_password_count"],
        summary=res["summary"],
        items=[BillUploadItemOut(**x) for x in res["items"]],
    )


@router.post("/bills/{doc_id}/unlock", response_model=BillUploadItemOut, summary="解锁待处理加密账单（手填密码或上传密码截图）")
async def unlock_bill(
    doc_id: int,
    password: Annotated[str | None, Form()] = None,
    password_image: Annotated[UploadFile | None, File()] = None,
    save_to_vault: Annotated[bool, Form()] = False,
    secret_label: Annotated[str, Form()] = "",
    secret_scope: Annotated[str, Form()] = "account",
    led: Ledger = Depends(deps.ledger),
    pipeline: BillPipeline = Depends(deps.bill_pipeline),
):
    img_tuple: tuple[str, str, bytes] | None = None
    if password_image is not None:
        data = await password_image.read(10 * 1024 * 1024 + 1)
        if len(data) > 10 * 1024 * 1024:
            raise ApiError(413, "image_too_large", "密码截图超过 10MB 上限")
        if data:
            img_tuple = (password_image.filename or "password.png", password_image.content_type or "image/png", data)
    try:
        res = await run_in_threadpool(
            pipeline.unlock_document,
            doc_id,
            password=password,
            password_image=img_tuple,
            save_to_vault=bool(save_to_vault),
            secret_label=secret_label,
            secret_scope=secret_scope,
        )
    except BillPipelineError as exc:
        if "不存在" in str(exc):
            raise not_found(f"账单 #{doc_id}")
        raise ApiError(422, "bill_unlock_failed", str(exc))
    return BillUploadItemOut(**res)


@router.post("/bills/{doc_id}/reparse", response_model=BillUploadItemOut, summary="从原件库或信封快照无损重解析某份账单")
def reparse_bill(
    doc_id: int,
    led: Ledger = Depends(deps.ledger),
    pipeline: BillPipeline = Depends(deps.bill_pipeline),
):
    try:
        res = pipeline.reparse_document(doc_id)
    except BillPipelineError as exc:
        if "不存在" in str(exc):
            raise not_found(f"账单 #{doc_id}")
        raise ApiError(400, "bill_reparse_failed", str(exc))
    return BillUploadItemOut(**res)


@router.post("/bills/sync-mail", response_model=StatementSyncResultOut, summary="手动触发专用邮箱全渠道对账单增量拉取（支持 HTML 与加密 PDF 附件）")
def sync_bills_mail(
    s: Settings = Depends(deps.settings),
    led: Ledger = Depends(deps.ledger),
    pipeline: BillPipeline = Depends(deps.bill_pipeline),
):
    if s.demo:
        return StatementSyncResultOut(
            status="ok",
            emails_scanned=0,
            statements_new=0,
            statements_failed=0,
            tx_inserted=0,
            tx_deduped=0,
            summary="演示模式下不连接真实邮箱，当前展示为编造示例账单",
        )
    try:
        res = pipeline.sync_imap(trigger="manual")
    except BillPipelineError as exc:
        raise ApiError(400, "bill_mail_sync_failed", str(exc))
    return StatementSyncResultOut(
        status=res["status"],
        emails_scanned=int(res.get("emails_scanned") or 0),
        statements_new=int(res.get("statements_new") or 0),
        statements_failed=int(res.get("statements_failed") or 0),
        tx_inserted=int(res.get("tx_inserted") or 0),
        tx_deduped=int(res.get("tx_deduped") or 0),
        summary=str(res.get("summary") or ""),
    )


@router.get("/accounts", response_model=AccountListOut, summary="资金账户列表（各储蓄卡、信用卡、微信、支付宝）")
def list_accounts(led: Ledger = Depends(deps.ledger)):
    return AccountListOut(items=[AccountOut(**a) for a in led.list_accounts()])


@router.post("/accounts", response_model=AccountOut, status_code=201, summary="新增或更新资金账户")
def create_account(body: AccountCreate, led: Ledger = Depends(deps.ledger)):
    try:
        acc = led.upsert_account(
            account_key=body.account_key,
            institution=body.institution,
            account_type=body.account_type,
            display_name=body.display_name,
            card_last4=body.card_last4,
            currency=body.currency,
        )
    except ValueError as exc:
        raise ApiError(400, "invalid_account", str(exc))
    full = next((a for a in led.list_accounts() if int(a["id"]) == int(acc["id"])), None)
    return AccountOut(**(full or {**acc, "enabled": bool(acc["enabled"])}))


@router.patch("/accounts/{account_id}", response_model=AccountOut, summary="更新资金账户名称、尾号或启停状态")
def patch_account(account_id: int, body: AccountPatch, led: Ledger = Depends(deps.ledger)):
    updated = led.patch_account(
        account_id,
        display_name=body.display_name,
        card_last4=body.card_last4,
        enabled=body.enabled,
    )
    if updated is None:
        raise not_found(f"账户 #{account_id}")
    full = next((a for a in led.list_accounts() if int(a["id"]) == int(account_id)), None)
    return AccountOut(**(full or {**updated, "enabled": bool(updated["enabled"])}))


@router.get("/secrets", response_model=BillSecretListOut, summary="常用账单加密密码簿列表（仅返回脱敏标签，永不返回明文）")
def list_secrets(led: Ledger = Depends(deps.ledger)):
    return BillSecretListOut(items=[BillSecretOut(**r) for r in led.list_secrets()])


@router.post("/secrets", response_model=BillSecretOut, status_code=201, summary="保存常用账单固定密码至 AES-256-GCM 加密密码簿")
def create_secret(
    body: BillSecretCreate,
    led: Ledger = Depends(deps.ledger),
    pipeline: BillPipeline = Depends(deps.bill_pipeline),
):
    try:
        rec = pipeline.save_secret_to_vault(
            led,
            password=body.password,
            label=body.label,
            scope=body.scope,
            account_id=body.account_id,
            institution=body.institution,
            hint=body.hint,
        )
    except (BillPipelineError, ValueError) as exc:
        raise ApiError(400, "invalid_secret", str(exc))
    return BillSecretOut(**rec)


@router.delete("/secrets/{secret_id}", status_code=204, summary="删除密码簿条目")
def delete_secret(secret_id: int, led: Ledger = Depends(deps.ledger)):
    if not led.delete_secret(secret_id):
        raise not_found(f"密码条目 #{secret_id}")
