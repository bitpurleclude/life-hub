# -*- coding: utf-8 -*-
"""收支记账与银行对账单同步契约模型。"""
from __future__ import annotations

from typing import Literal

from pydantic import Field

from lifehub.api.common import CamelModel
from lifehub.api.schemas.common import CashflowPointOut, Direction, TxStatus

# ================================================================ 收支
class LinkOut(CamelModel):
    kind: str
    kind_label: str
    note: str
    side: Literal["parent", "child"]    # 对方是这笔的上游还是下游
    other_id: int
    other_tx_time: str
    other_amount_yuan: float
    other_counterparty: str
    other_item: str


class TransactionOut(CamelModel):
    id: int
    platform: str
    platform_label: str
    account_key: str = ""
    tx_time: str                        # YYYY-MM-DD HH:MM:SS
    date: str
    time: str                           # HH:MM
    amount_yuan: float = Field(description="带符号：支出为负、收入为正")
    net_amount_yuan: float | None = Field(
        default=None,
        description="存在 AA 回款冲抵时的带符号净金额（支出为负）；无冲抵时为 None",
    )
    aa_offset_yuan: float = Field(default=0.0, description="主单已关联的 AA 回款冲抵总额（元）")
    aa_offset_count: int = Field(default=0, description="主单已关联的 AA 回款笔数")
    aa_parent_id: int | None = Field(default=None, description="作为 AA 回款子单时指向的支出主单 ID")
    direction: Direction = Field(description="生效方向，人工改过的优先；收支统计只算 expense 和 income")
    summary: str
    counterparty: str
    item: str
    pay_method: str
    order_no: str
    balance_yuan: float | None          # 仅银行卡流水有
    category: str | None                # 生效类目（人工优先于自动）
    category_auto: str | None
    category_user: str | None
    note: str
    classify_by: str                    # 自动分类依据
    status: TxStatus = Field(description="界面状态：标了重复算重复，带待确认标记算待确认，其余算已确认")
    manually_confirmed: bool = Field(description="人工动过这一笔（改过类目、点过确认）；不等于 status")
    duplicate_of: int | None            # 是哪一笔的重复
    source: str
    trip_id: int | None = Field(default=None, description="归属的行程 ID（未归属为 None）")
    trip_name: str | None = Field(default=None, description="归属的行程名称")
    links: list[LinkOut] = Field(default_factory=list)


class GroupOut(CamelModel):
    key: str
    label: str
    count: int
    amount_yuan: float
    ratio: float


class TotalsOut(CamelModel):
    spend_yuan: float
    income_yuan: float
    net_yuan: float
    savings_rate: float | None = None
    transfer_out_yuan: float
    transfer_in_yuan: float
    balance_opening_yuan: float | None
    balance_closing_yuan: float | None


class LedgerOverviewOut(CamelModel):
    from_month: str | None
    to_month: str | None
    totals: TotalsOut
    by_platform: list[GroupOut]
    by_category: list[GroupOut]
    monthly: list[CashflowPointOut]
    pending_count: int
    exclude_trips: bool = False
    excluded_trip_expense_yuan: float = 0.0
    excluded_trip_count: int = 0


class CalendarQuery(CamelModel):
    year: int = Field(ge=1970, le=2100)
    month: int | None = Field(None, ge=1, le=12)


class PanoramaQuery(CamelModel):
    demo: bool = False


class DayQuery(CamelModel):
    demo: bool = False


class CalendarMonthOut(CamelModel):
    month: str
    expense_yuan: float
    income_yuan: float
    tx_count: int


class CalendarDayOut(CamelModel):
    date: str
    expense_yuan: float
    income_yuan: float
    tx_count: int


class CalendarOut(CamelModel):
    year: int
    available_years: list[int]
    months: list[CalendarMonthOut]      # 这一年的 12 个月，没有数据的月份金额为 0
    days: list[CalendarDayOut]          # 只有给了 month 才返回，按日汇总


class PanoramaDayOut(CamelModel):
    expense_yuan: float
    income_yuan: float
    tx_count: int


class PanoramaMonthOut(CamelModel):
    month: int                          # 1..12
    key: str                            # YYYY-MM
    expense_yuan: float
    income_yuan: float
    net_yuan: float
    tx_count: int
    days: dict[str, PanoramaDayOut]     # key 为 "1".."31"（仅有记录的日子）


class PanoramaYearOut(CamelModel):
    year: int
    expense_yuan: float
    income_yuan: float
    net_yuan: float
    tx_count: int
    active_months: int
    months: list[PanoramaMonthOut]      # 固定 12 个月


class PanoramaPeakMonthOut(CamelModel):
    key: str
    expense_yuan: float
    count: int


class PanoramaPeakYearOut(CamelModel):
    year: int
    expense_yuan: float


class PanoramaTotalsOut(CamelModel):
    expense_yuan: float
    income_yuan: float
    net_yuan: float
    tx_count: int
    years: int
    active_months: int
    monthly_avg_yuan: float
    peak_month: PanoramaPeakMonthOut | None
    peak_year: PanoramaPeakYearOut | None
    range_label: str
    first_month: str
    last_month: str


class PanoramaOut(CamelModel):
    mode: Literal["ledger", "demo"]
    years: list[PanoramaYearOut]
    totals: PanoramaTotalsOut


class DayOut(CamelModel):
    date: str
    expense_yuan: float
    income_yuan: float
    tx_count: int
    items: list[TransactionOut]


class MonthGroupOut(CamelModel):
    key: str
    label: str
    count: int
    amount_yuan: float
    ratio: float
    prev_amount_yuan: float | None
    mom_ratio: float | None


class MonthOut(CamelModel):
    month: str
    available_months: list[str]
    expense_yuan: float
    income_yuan: float
    net_yuan: float
    savings_rate: float | None = None
    prev_expense_yuan: float | None
    prev_income_yuan: float | None
    expense_mom_ratio: float | None
    income_mom_ratio: float | None
    by_category: list[MonthGroupOut]
    by_platform: list[MonthGroupOut]
    top_expenses: list[TransactionOut]
    exclude_trips: bool = False
    excluded_trip_expense_yuan: float = 0.0
    excluded_trip_count: int = 0


class TransactionQuery(CamelModel):
    month: str | None = None            # YYYY-MM
    date: str | None = None             # YYYY-MM-DD
    platform: str | None = None
    account_key: str | None = None
    document_id: int | None = None
    category: str | None = None
    direction: Direction | None = None
    status: TxStatus | None = None
    q: str | None = None                # 关键词，匹配对方、摘要、商品
    page: int = Field(1, ge=1)
    page_size: int = Field(50, ge=1, le=500)


class TransactionListOut(CamelModel):
    total: int
    page: int
    page_size: int
    items: list[TransactionOut]


class TransactionPatch(CamelModel):
    """只允许改分类、备注、确认、重复标记；金额和交易本身不可改。"""

    category: str | None = None
    note: str | None = None             # 空字符串表示清空
    confirmed: bool | None = None       # true = 确认这笔的归类（去掉待确认标记）
    duplicate_of: int | None = None     # 把本笔标记为某笔的重复，并从统计里剔除
    clear_dup: bool = False             # 撤销重复标记


class PendingOut(CamelModel):
    count: int
    items: list[TransactionOut]


class TransfersOut(CamelModel):
    count: int
    out_yuan: float
    in_yuan: float
    items: list[TransactionOut]


class AaCandidateQuery(CamelModel):
    window_days: int = Field(default=7, ge=1, le=60)
    q: str | None = None


class AaCandidateOut(CamelModel):
    tx: TransactionOut
    score: int
    recommended: bool
    reason: str
    days_diff: int | None = None
    already_linked: bool = False
    linked_to_other_id: int | None = None


class AaCandidatesOut(CamelModel):
    parent: TransactionOut
    window_days: int
    items: list[AaCandidateOut]


class AaOffsetCreate(CamelModel):
    child_ids: list[int] = Field(min_length=1, max_length=50)
    note: str = Field(default="", max_length=120)


class InboxFileOut(CamelModel):
    name: str
    size_bytes: int
    platform: str
    platform_label: str
    status: str


class ReconFindingOut(CamelModel):
    level: str
    code: str
    message: str


class ReconOut(CamelModel):
    ts: str
    ok: bool
    findings: list[ReconFindingOut]


class ImportHistoryOut(CamelModel):
    id: int
    ts: str
    platform: str
    platform_label: str
    name: str
    rows_new: int
    rows_dup: int
    status: str
    message: str


class ReportFileOut(CamelModel):
    name: str
    size_bytes: int
    kind: str
    demo: bool


class ImportsOut(CamelModel):
    inbox: list[InboxFileOut]
    last_recon: ReconOut | None
    history: list[ImportHistoryOut]
    files: list[ReportFileOut]
    capabilities: dict[str, bool]       # 这个实例支持哪些生成动作


class ImportRunOut(CamelModel):
    status: str
    message: str
    rows_new: int
    rows_dup: int
    unclaimed_edits: int = 0


class RuleOut(CamelModel):
    id: int
    platform: str
    platform_label: str
    scope: str
    scope_label: str                   # scope 的中文名
    pattern: str
    category: str
    note: str
    amount_yuan: float | None
    date: str | None
    priority: int
    enabled: bool
    builtin: bool                      # 内置规则不能删，只能停用


class RuleCreate(CamelModel):
    platform: str = Field(
        description="平台代码：any 任意平台；bank 银行卡、cmb_credit 招行信用卡、icbc_credit 工行信用卡、alipay 支付宝、jd 京东、meituan 美团、wechat 微信支付"
    )
    scope: str = Field(description="匹配哪个字段：any 全部文本；counterparty 对方；item 商品；summary 摘要；pay 支付方式")
    pattern: str = Field(min_length=1, max_length=100, description="关键词，包含即命中")
    category: str = Field(description="命中后归到的类目名，要是类目表里已有的")
    note: str = ""
    amount_yuan: float | None = Field(None, gt=0, description="可选：金额绝对值相等才命中")
    date: str | None = Field(None, description="可选：交易日期完全相等才命中，格式 YYYY-MM-DD")
    priority: int = Field(100, ge=0, le=1000, description="数字小的先匹配")


class RulePatch(CamelModel):
    enabled: bool


class CategoryOut(CamelModel):
    name: str
    kind: str
    star: bool
    display_order: int
    note: str


class CategoryListOut(CamelModel):
    items: list[CategoryOut]


class RuleListOut(CamelModel):
    items: list[RuleOut]


class StoredFilesOut(CamelModel):
    stored: list[InboxFileOut]



# ================================================================ 收支：银行信用卡对账单自动同步
class BillStatementOut(CamelModel):
    id: int
    bank_code: str
    bank_label: str
    bill_period: str
    cycle_start: str | None = None
    cycle_end: str | None = None
    due_date: str | None = None
    currency: str = "CNY"
    prev_balance_yuan: float | None = None
    new_charges_yuan: float | None = None
    payments_credits_yuan: float | None = None
    statement_total_yuan: float | None = None
    parsed_net_yuan: float | None = None
    reconcile_diff_yuan: float | None = None
    tx_count: int = 0
    status: str
    parser_version: str
    email_subject: str = ""
    error_message: str = ""
    imported_at: str


class MailSyncStateOut(CamelModel):
    mailbox_key: str
    last_uid: int = 0
    last_sync_at: str | None = None
    last_status: str = "idle"
    last_error: str = ""


class MailSyncRunOut(CamelModel):
    id: int
    started_at: str
    finished_at: str | None = None
    trigger: str
    emails_scanned: int = 0
    statements_new: int = 0
    statements_failed: int = 0
    tx_inserted: int = 0
    tx_deduped: int = 0
    status: str
    summary: str = ""


class StatementsOut(CamelModel):
    configured: bool
    scheduler_enabled: bool
    sync_hours: str
    sync_states: list[MailSyncStateOut]
    recent_runs: list[MailSyncRunOut]
    items: list[BillStatementOut]


class StatementSyncResultOut(CamelModel):
    status: str
    emails_scanned: int = 0
    statements_new: int = 0
    statements_failed: int = 0
    tx_inserted: int = 0
    tx_deduped: int = 0
    summary: str = ""


class StatementActionOut(CamelModel):
    status: str
    statement_id: int | None = None
    bank_code: str | None = None
    bill_period: str | None = None
    rows_inserted: int = 0
    rows_deduped: int = 0
    reconcile_diff_yuan: float | None = None
    message: str = ""


# ================================================================ 收支：全渠道统一账单中心（v2）
class AccountOut(CamelModel):
    id: int
    account_key: str
    institution: str
    account_type: str
    display_name: str
    card_last4: str = ""
    currency: str = "CNY"
    enabled: bool = True
    tx_count: int = 0
    last_tx_date: str | None = None
    latest_balance_yuan: float | None = None
    latest_bill_period: str | None = None
    latest_statement_total_yuan: float | None = None
    latest_due_date: str | None = None


class AccountCreate(CamelModel):
    account_key: str = Field(min_length=2, max_length=64, description="唯一账户标识，如 debit:cmb:1234")
    institution: str = Field(default="", max_length=40)
    account_type: Literal["debit", "credit", "wallet", "credit_line"] = "debit"
    display_name: str = Field(min_length=1, max_length=60)
    card_last4: str = Field(default="", max_length=4)
    currency: str = Field(default="CNY", max_length=8)


class AccountPatch(CamelModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=60)
    card_last4: str | None = Field(default=None, max_length=4)
    enabled: bool | None = None


class AccountListOut(CamelModel):
    items: list[AccountOut]


class BillSecretOut(CamelModel):
    """加密密码簿脱敏记录（绝不返回密码明文或密文）。"""

    id: int
    scope: str
    account_id: int | None = None
    account_name: str | None = None
    institution: str = ""
    label: str
    hint: str = ""
    last_used_at: str | None = None
    created_at: str


class BillSecretCreate(CamelModel):
    scope: Literal["account", "institution", "global"] = "account"
    account_id: int | None = None
    institution: str = Field(default="", max_length=40)
    label: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=64, description="仅服务端加密保存，绝不回显")
    hint: str = Field(default="", max_length=120)


class BillSecretListOut(CamelModel):
    items: list[BillSecretOut]


class BillDocumentOut(CamelModel):
    id: int
    source_type: str
    channel: str
    channel_label: str
    account_id: int | None = None
    account_key: str = ""
    orig_filename: str
    file_format: str
    is_encrypted: bool = False
    unlock_method: str = "none"
    status: str
    bill_period: str = ""
    date_from: str | None = None
    date_to: str | None = None
    due_date: str | None = None
    currency: str = "CNY"
    opening_balance_yuan: float | None = None
    closing_balance_yuan: float | None = None
    statement_total_yuan: float | None = None
    parsed_net_yuan: float | None = None
    reconcile_diff_yuan: float | None = None
    rows_total: int = 0
    rows_new: int = 0
    rows_dup: int = 0
    rows_cross_deduped: int = 0
    parser_version: str = ""
    email_subject: str = ""
    error_message: str = ""
    imported_at: str


class BillUploadItemOut(CamelModel):
    status: str
    document_id: int | None = None
    filename: str
    channel: str = "unknown"
    channel_label: str = "未知渠道"
    bill_period: str = ""
    rows_new: int = 0
    rows_dup: int = 0
    rows_cross_deduped: int = 0
    reconcile_diff_yuan: float | None = None
    is_encrypted: bool = False
    unlock_method: str = "none"
    message: str = ""


class BillUploadResultOut(CamelModel):
    imported_count: int = 0
    needs_password_count: int = 0
    duplicate_count: int = 0
    failed_count: int = 0
    extracted_password_count: int = 0
    summary: str = ""
    items: list[BillUploadItemOut] = Field(default_factory=list)


class BillCenterOut(CamelModel):
    mail_configured: bool
    vision_configured: bool
    scheduler_enabled: bool
    sync_hours: str
    pending_unlock_count: int
    pending_unlock: list[BillDocumentOut]
    documents: list[BillDocumentOut]
    accounts: list[AccountOut]
    sync_states: list[MailSyncStateOut]
    recent_runs: list[MailSyncRunOut]
    last_recon: ReconOut | None = None
    files: list[ReportFileOut] = Field(default_factory=list)
    capabilities: dict[str, bool] = Field(default_factory=dict)
