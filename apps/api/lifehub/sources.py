# -*- coding: utf-8 -*-
"""源数据的结构与加载：把 事实/ 和各事项目录里的 YAML、Markdown 读成一个 World。

全系统只有这里读源文件。结构错误不抛异常，而是收进 World.errors，
由检查闸门（python -m lifehub check）和 /api/v1/checks 报出来。

约定：金额单位一律为元；任意层级可以写 `_comment` 键当注释，加载时会被丢掉。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
import re
from typing import Any, Literal

import calendar
import threading
import time

import yaml
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, TypeAdapter, ValidationError
from typing import Annotated

MatterType = Literal["decision", "record", "ops"]
TaskKind = Literal["verify", "decision", "action"]
TaskStatus = Literal["open", "done", "dismissed"]
Repayment = Literal["equal_installment", "equal_principal"]
CostAutoRule = Literal["none", "deed_tax", "emergency"]

STRICT = ConfigDict(extra="forbid")


def _to_date(v: Any) -> Any:
    """口径日常常只到月（如 2026-09）：当作该月最后一天。"""
    if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}", v):
        y, m = int(v[:4]), int(v[5:])
        return date(y, m, calendar.monthrange(y, m)[1])
    return v


Dateish = Annotated[date, BeforeValidator(_to_date)]


# ---------------------------------------------------------------- 事实库
class Dated(BaseModel):
    """带口径日、出处、口径说明的一个事实。confirmed=false 表示还没经你确认。"""

    model_config = STRICT

    value: float
    as_of: Dateish
    source: str = Field(min_length=1)
    basis: str = ""
    confirmed: bool = True


class Income(BaseModel):
    model_config = STRICT
    monthly_net_yuan: Dated


class Living(BaseModel):
    model_config = STRICT
    narrow_monthly_yuan: Dated
    full_monthly_yuan: Dated
    cash_save_monthly_yuan: Dated


class Savings(BaseModel):
    model_config = STRICT
    cash_yuan: Dated
    cap_yuan: Dated | None = None


class HousingFund(BaseModel):
    model_config = STRICT
    monthly_deposit_yuan: Dated
    balance_yuan: Dated


class Profile(BaseModel):
    model_config = STRICT
    as_of: Dateish
    income: Income
    living: Living
    savings: Savings
    housing_fund: HousingFund
    household: dict[str, Any] = Field(default_factory=dict)


class PurchaseTax(BaseModel):
    model_config = STRICT
    rate: float
    vat_rate: float
    valid_until: Dateish | None = None
    basis: str = ""


class InsuranceFirstYear(BaseModel):
    model_config = STRICT
    rate_of_price: float
    basis: str = ""


class Subsidy(BaseModel):
    model_config = STRICT
    rate: float
    cap_yuan: float
    deadline: Dateish | None = None
    region: str = ""
    basis: str = ""
    conditions: str = ""


class AutoLoanPolicy(BaseModel):
    model_config = STRICT
    fee_rate: float
    months_default: int
    method: str
    basis: str = ""


class AutoPolicy(BaseModel):
    model_config = STRICT
    as_of: Dateish
    sources: list[str] = Field(default_factory=list)
    purchase_tax: PurchaseTax
    insurance_first_year: InsuranceFirstYear
    registration_fee_yuan: float
    scrappage_subsidy: Subsidy
    trade_in_subsidy: Subsidy
    auto_loan: AutoLoanPolicy


class FirstHomePolicy(BaseModel):
    model_config = STRICT
    min_down_ratio: float
    deed_tax_rate: float
    basis: str = ""


class HousingFundLoanPolicy(BaseModel):
    model_config = STRICT
    annual_rate: float
    max_years_new: int
    max_years_second_hand: int
    direct_down_payment_new_home: bool
    basis: str = ""


class CommercialLoanPolicy(BaseModel):
    model_config = STRICT
    annual_rate: float


class HousingPolicy(BaseModel):
    model_config = STRICT
    as_of: Dateish
    sources: list[str] = Field(default_factory=list)
    first_home: FirstHomePolicy
    housing_fund_loan: HousingFundLoanPolicy
    commercial_loan: CommercialLoanPolicy


# ---------------------------------------------------------------- 事项通用
class MatterMeta(BaseModel):
    model_config = STRICT
    key: str
    name: str
    type: MatterType
    as_of: Dateish
    stage: str = ""
    headline: str = ""
    next_action: str = ""
    route: str


class Task(BaseModel):
    model_config = STRICT
    id: str
    kind: TaskKind
    matter: str
    title: str
    detail: str = ""
    proposal: str = ""
    deadline: Dateish | None = None
    as_of: Dateish | None = None


class LogEntry(BaseModel):
    model_config = STRICT
    date: Dateish
    version: str
    title: str = ""
    text: str = ""


# ---------------------------------------------------------------- 买车
class Axis(BaseModel):
    model_config = STRICT
    key: str
    name: str
    weight: float
    rubric: str = ""
    page_label: str = ""


class LadderStep(BaseModel):
    model_config = STRICT
    max_first_payment_yuan: float | None
    score: float


class PurchaseLadder(BaseModel):
    model_config = STRICT
    scenario: dict[str, Any]
    steps: list[LadderStep]


class RedLines(BaseModel):
    model_config = STRICT
    status: str
    monthly_payment_yuan: float
    monthly_total_yuan: float


class StatusDef(BaseModel):
    model_config = STRICT
    key: str
    label: str
    order: int


class PlanOption(BaseModel):
    model_config = STRICT
    id: str
    label: str
    description: str = ""              # 一句话说明前提，页面上跟着按钮显示


class Freshness(BaseModel):
    model_config = STRICT
    price_days: int = 30
    sales_days: int = 45
    score_days: int = 60
    profile_days: int = 60
    policy_days: int = 90


class Display(BaseModel):
    model_config = STRICT
    down_payment_options: list[float] = Field(default_factory=lambda: [0.3, 0.4, 0.5])
    default_down_payment: float = 0.3
    months: int = 60
    plan_options: list[PlanOption] = Field(default_factory=list)


class TagRules(BaseModel):
    """自动判定标签的规则阈值：改规则只改 规则.yaml，不再在车型上硬编码判断结论。"""

    model_config = STRICT
    preferred_powertrain: Literal["bev", "phev", "reev"] = "bev"
    preferred_seats: int = 5
    prefer_huawei_adas: bool = True
    require_city_nca: bool = True
    latest_huawei_gen: str = "5"
    low_price_threshold_yuan: float = 150000
    brand_sales_warn: int = 3000
    model_sales_danger: int = 1500
    model_sales_safe: int = 5000
    promo_expiring_days: int = 14


class AffordabilityRules(BaseModel):
    """影响“买得起”结论的核心口径参数，统一在 买车/规则.yaml 维护。"""

    model_config = STRICT
    emergency_months: int = 3
    reserve_savings_ratio: float = 0.20
    fallback_upkeep_monthly_yuan: float = 720.0
    complete_month_min_day: int = 25
    ledger_sample_months: int = 6


class CarRules(BaseModel):
    model_config = STRICT
    as_of: Dateish
    axes: list[Axis]
    purchase_ladder: PurchaseLadder
    red_lines: RedLines
    status_definitions: list[StatusDef]
    body_types: dict[str, str] = Field(default_factory=dict)
    freshness: Freshness = Freshness()
    display: Display = Display()
    tag_rules: TagRules = TagRules()
    affordability: AffordabilityRules = AffordabilityRules()


class FinancePolicy(BaseModel):
    """品牌或车型级别的金融与权益条件（车型未填时自动继承品牌）。"""

    model_config = STRICT
    summary: str = ""
    zero_interest_months: int = 0
    zero_interest_cap_yuan: float | None = None
    promo_fee_rate: float | None = None
    min_down_payment_yuan: float | None = None
    cash_discount_yuan: float = 0
    trade_in_bonus_yuan: float = 0
    adas_voucher_yuan: float = 0
    valid_until: Dateish | None = None
    note: str = ""


class WarrantyPolicy(BaseModel):
    """质保与免费保养政策（车型未填时自动继承品牌）。"""

    model_config = STRICT
    powertrain_lifetime: bool = False
    free_maintenance_years: int = 0
    summary: str = ""


class CarBrand(BaseModel):
    """品牌级结构化条件：月销、华为合作层级、本地渠道、金融与质保政策统一维护于此。"""

    model_config = STRICT
    id: str
    name: str
    parent_group: str = ""
    huawei_relation: Literal["hima", "hi_plus", "qiankun", "none"] = "none"
    monthly_sales: int | None = None
    sales_month: str = ""
    sales_trend: str = ""
    has_local_store: bool = False
    dealer_note: str = ""
    finance_policy: FinancePolicy = Field(default_factory=FinancePolicy)
    warranty: WarrantyPolicy = Field(default_factory=WarrantyPolicy)
    as_of: Dateish


class CarSpecs(BaseModel):
    """车辆核心配置参数，用于决赛圈全面对比。"""

    model_config = STRICT
    dimensions_mm: str = ""
    wheelbase_mm: int | None = None
    battery_kwh: str = ""
    cltc_km: int | None = None
    voltage_platform: str = ""
    charge_rate: str = ""
    zero_to_hundred_s: float | None = None
    cockpit: str = ""
    chassis: str = ""
    comfort: str = ""
    trunk_l: str = ""


class Car(BaseModel):
    model_config = STRICT
    id: str
    brand_id: str | None = None
    name: str
    status: str
    market_stage: Literal["on_sale", "upcoming", "facelift_expected", "discontinued"] = "on_sale"
    launch_window: str = ""
    facelift_note: str = ""
    body_type: str = "suv"
    seats: int = 5
    powertrain_kind: Literal["bev", "phev", "reev"] = "bev"
    powertrain: str = ""
    adas_vendor: Literal["huawei", "byd", "momenta", "self", "other"] = "other"
    adas_gen: str = ""
    adas_level: Literal["ultra", "max", "pro", "se", "non_huawei", "tbd"] = "non_huawei"
    adas_tier: str = ""
    adas_desc: str = ""
    city_nca: bool = False
    lidar: str = ""
    guide_price_yuan: float | None = None
    price_yuan: float
    price_as_of: Dateish | None = None
    interest_free: bool = False
    upkeep_monthly_yuan: float = 0
    model_monthly_sales: int | None = None
    sales_month: str = ""
    sales_status: Literal["verified", "pending_new_model", "unverified"] = "unverified"
    finance_offer: FinancePolicy | None = None
    warranty_override: WarrantyPolicy | None = None
    specs: CarSpecs | None = None
    scores: dict[str, float]
    manual_caveats: list[str] = Field(default_factory=list)
    note: str = ""
    as_of: Dateish


class CarAnchor(BaseModel):
    model_config = STRICT
    first_payment_0p1w_yuan: float | None = None
    upfront_0p1w_yuan: float | None = None
    monthly_payment_yuan: float | None = None
    monthly_total_yuan: float | None = None
    income_ratio_pct: float | None = None
    weighted: float | None = None


class CarAnchors(BaseModel):
    model_config = STRICT
    cars: dict[str, CarAnchor] = Field(default_factory=dict)


# ---------------------------------------------------------------- 房产
class CostItem(BaseModel):
    model_config = STRICT
    key: str
    label: str
    amount_yuan: float
    enabled: bool = True
    auto_rule: CostAutoRule | None = None


class Loan(BaseModel):
    model_config = STRICT
    kind: Literal["fund", "commercial"]
    principal_yuan: float
    annual_rate: float
    years: int
    method: Repayment = "equal_installment"


class HouseScenario(BaseModel):
    model_config = STRICT
    id: str
    name: str
    recommended: bool = False
    price_yuan: float
    down_yuan: float
    fund_direct: bool
    cost_items: list[CostItem]
    loans: list[Loan]
    note: str = ""


class HouseAnchor(BaseModel):
    model_config = STRICT
    scenario_id: str
    months_to_ready: int | None = None
    monthly_payment_yuan: float | None = None


class HouseData(BaseModel):
    model_config = STRICT
    as_of: Dateish
    start_date: Dateish | None = None
    sources: list[str] = Field(default_factory=list)
    scenarios: list[HouseScenario]
    anchors: list[HouseAnchor] = Field(default_factory=list)


class CarRadarDefaults(BaseModel):
    """买车情报雷达的默认配置（来自 买车/雷达配置.yaml，不含个人财务隐私）。"""

    model_config = STRICT
    as_of: Dateish | None = None
    region: str = ""
    price_min_yuan: int = Field(default=100000, ge=0)
    price_max_yuan: int = Field(default=250000, ge=0)
    target_profile: str = ""
    routine_interval_days: int = Field(default=3, ge=1, le=30)
    routine_run_time: str = Field(default="08:30", pattern=r"^\d{2}:\d{2}$")
    monthly_enabled: bool = True
    monthly_day: int = Field(default=12, ge=1, le=28)
    monthly_run_time: str = Field(default="09:00", pattern=r"^\d{2}:\d{2}$")
    lookback_days_routine: int = Field(default=14, ge=1, le=90)
    lookback_days_monthly: int = Field(default=35, ge=7, le=180)
    focus_topics: list[str] = Field(default_factory=list)
    watch_keywords: list[str] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)
    trusted_sources: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- World
@dataclass
class Note:
    key: str
    title: str
    markdown: str


@dataclass
class World:
    """一次加载的全部源。计算内核和接口只读这里，不再碰文件。"""

    root: Path
    demo: bool
    errors: list[str] = field(default_factory=list)
    errors_by_matter: dict[str | None, list[str]] = field(default_factory=dict)
    profile: Profile | None = None
    auto_policy: AutoPolicy | None = None
    housing_policy: HousingPolicy | None = None
    matters: dict[str, MatterMeta] = field(default_factory=dict)
    brands: list[CarBrand] = field(default_factory=list)
    cars: list[Car] = field(default_factory=list)
    car_rules: CarRules | None = None
    car_anchors: dict[str, CarAnchor] = field(default_factory=dict)
    car_radar_config: CarRadarDefaults | None = None
    house: HouseData | None = None
    tasks: list[Task] = field(default_factory=list)
    changelog: dict[str, list[LogEntry]] = field(default_factory=dict)
    notes: dict[str, list[Note]] = field(default_factory=dict)
    conclusion: dict[str, tuple[date | None, str]] = field(default_factory=dict)
    matter_data: dict[str, Any] = field(default_factory=dict)  # 预留扩展槽：新事项数据可挂入此映射，无需硬编码字段

    def errors_for(self, matter: str | None) -> list[str]:
        """返回与指定事项相关的加载错误（公共事实库错误 + 该事项自身错误）。"""
        shared = list(self.errors_by_matter.get(None, ()))
        if matter is None:
            return shared
        return shared + list(self.errors_by_matter.get(matter, ()))

    def brand_map(self) -> dict[str, CarBrand]:
        return {b.id: b for b in self.brands}

    def scenario(self, scenario_id: str | None) -> HouseScenario | None:
        if not self.house or not self.house.scenarios:
            return None
        for s in self.house.scenarios:
            if s.id == scenario_id or (scenario_id is None and s.recommended):
                return s
        return self.house.scenarios[0] if scenario_id is None else None


CAR_FILES = {
    "brands": "数据/品牌.yaml",
    "data": "数据/车选.yaml",
    "rules": "规则.yaml",
    "anchors": "锚点.yaml",
    "radar": "雷达配置.yaml",
}
HOUSE_FILES = {"data": "数据/购房方案.yaml"}


def _strip(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _strip(v) for k, v in obj.items() if k != "_comment"}
    if isinstance(obj, list):
        return [_strip(v) for v in obj]
    return obj


class _Loader:
    def __init__(self, root: Path):
        self.root = root
        self.errors: list[str] = []
        self.errors_by_matter: dict[str | None, list[str]] = {}

    def add_error(self, msg: str, matter: str | None = None) -> None:
        self.errors.append(msg)
        self.errors_by_matter.setdefault(matter, []).append(msg)

    def yaml(self, rel: str, *, required: bool = False, matter: str | None = None) -> Any | None:
        path = self.root / rel
        if not path.is_file():
            if required:
                self.add_error(f"{rel}: 缺少必需的源文件", matter)
            return None
        try:
            return _strip(yaml.safe_load(path.read_text(encoding="utf-8")))
        except yaml.YAMLError as exc:
            self.add_error(f"{rel}: YAML 语法错误：{exc}", matter)
            return None

    def valid(self, model: Any, data: Any, rel: str, default: Any = None, *, matter: str | None = None) -> Any:
        if data is None:
            return default
        try:
            return TypeAdapter(model).validate_python(data)
        except ValidationError as exc:
            for err in exc.errors():
                loc = ".".join(str(x) for x in err["loc"]) or "根"
                self.add_error(f"{rel}: {loc}: {err['msg']}", matter)
            return default

    def text(self, rel: str) -> str | None:
        path = self.root / rel
        return path.read_text(encoding="utf-8") if path.is_file() else None


def _load_car_matter(w: World, ld: _Loader, base: str) -> None:
    w.brands = ld.valid(list[CarBrand], ld.yaml(f"{base}/{CAR_FILES['brands']}", required=True, matter="car"),
                        f"{base}/{CAR_FILES['brands']}", [], matter="car")
    w.cars = ld.valid(list[Car], ld.yaml(f"{base}/{CAR_FILES['data']}", required=True, matter="car"),
                      f"{base}/{CAR_FILES['data']}", [], matter="car")
    w.car_rules = ld.valid(CarRules, ld.yaml(f"{base}/{CAR_FILES['rules']}", required=True, matter="car"),
                           f"{base}/{CAR_FILES['rules']}", matter="car")
    anchors = ld.valid(CarAnchors, ld.yaml(f"{base}/{CAR_FILES['anchors']}", required=True, matter="car"),
                       f"{base}/{CAR_FILES['anchors']}", matter="car")
    w.car_anchors = anchors.cars if anchors else {}
    radar_raw = ld.yaml(f"{base}/{CAR_FILES['radar']}", required=False, matter="car")
    w.car_radar_config = (
        ld.valid(CarRadarDefaults, radar_raw, f"{base}/{CAR_FILES['radar']}", CarRadarDefaults(), matter="car")
        if radar_raw is not None
        else CarRadarDefaults()
    )


def _load_house_matter(w: World, ld: _Loader, base: str) -> None:
    w.house = ld.valid(HouseData, ld.yaml(f"{base}/{HOUSE_FILES['data']}", required=True, matter="house"),
                       f"{base}/{HOUSE_FILES['data']}", matter="house")


# 事项装载注册表：新增事项时在此登记 key -> 装载函数即可
MATTER_LOADERS = {
    "car": _load_car_matter,
    "house": _load_house_matter,
}


def load_world(root: Path, demo: bool = False) -> World:
    ld = _Loader(root)
    w = World(root=root, demo=demo, errors=ld.errors, errors_by_matter=ld.errors_by_matter)
    if not root.is_dir():
        ld.add_error(f"{root}: 数据根目录不存在", None)
        return w
    w.profile = ld.valid(Profile, ld.yaml("事实/个人画像.yaml", required=True, matter=None), "事实/个人画像.yaml", matter=None)
    w.auto_policy = ld.valid(AutoPolicy, ld.yaml("事实/政策/购车.yaml", required=True, matter="car"), "事实/政策/购车.yaml", matter="car")
    w.housing_policy = ld.valid(HousingPolicy, ld.yaml("事实/政策/公积金.yaml", required=True, matter="house"), "事实/政策/公积金.yaml", matter="house")
    task_files: list[tuple[str, str, list[Task]]] = []
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        meta_data = ld.yaml(f"{d.name}/事项.yaml", matter=None)
        if meta_data is None:
            continue
        meta = ld.valid(MatterMeta, meta_data, f"{d.name}/事项.yaml", matter=None)
        if meta is None:
            continue
        w.matters[meta.key] = meta
        base = d.name
        task_files.append((
            f"{base}/待办.yaml",
            meta.key,
            ld.valid(list[Task], _items(ld.yaml(f"{base}/待办.yaml", matter=meta.key)), f"{base}/待办.yaml", [], matter=meta.key),
        ))
        w.changelog[meta.key] = ld.valid(
            list[LogEntry], _items(ld.yaml(f"{base}/日志.yaml", matter=meta.key)), f"{base}/日志.yaml", [], matter=meta.key,
        )
        md = ld.text(f"{base}/结论.md")
        if md:
            w.conclusion[meta.key] = (_conclusion_date(md, meta.as_of), md)
        notes = []
        folder = d / "资料"
        for p in sorted(folder.glob("*.md")) if folder.is_dir() else []:
            text = p.read_text(encoding="utf-8")
            notes.append(Note(p.stem, _title(text, p.stem), text))
        w.notes[meta.key] = notes
        loader_fn = MATTER_LOADERS.get(meta.key)
        if loader_fn is not None:
            loader_fn(w, ld, base)
    # 待办按自身的 matter 字段归集，放在哪个目录都行；指向不存在的事项则报错
    for rel, src_matter, tasks in task_files:
        for t in tasks:
            if t.matter in w.matters:
                w.tasks.append(t)
            else:
                ld.add_error(f"{rel}: {t.id}: matter 指向不存在的事项 {t.matter}", src_matter)
    return w


def _items(data: Any) -> Any | None:
    """待办、日志文件的外层是 {items: [...]}。"""
    return None if data is None else data.get("items", [])


def _title(markdown: str, fallback: str) -> str:
    for line in markdown.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def _conclusion_date(markdown: str, fallback: date) -> date | None:
    m = re.search(r"口径日[：:]\s*(\d{4}-\d{2}-\d{2})", markdown)
    return date.fromisoformat(m.group(1)) if m else fallback


WORLD_CACHE_TTL_S = 1.0
_cache: dict[tuple[str, bool], tuple[float, tuple, World]] = {}
_cache_lock = threading.RLock()

_MATTER_ROOT_YAML_MD = {".yaml", ".yml", ".md"}
_MATTER_SUBDIRS = ("数据", "资料")


def clear_world_cache() -> None:
    """清空源数据缓存（测试或强制刷新用）。"""
    with _cache_lock:
        _cache.clear()


def signature(root: Path) -> tuple:
    """只扫描真正参与加载的源文件：事实/** 与各事项目录根下 yaml/md 及 数据/、资料/ 子目录，忽略开发文档等无关文件。"""
    if not root.is_dir():
        return ()
    sig: list[tuple[str, int]] = []
    facts_dir = root / "事实"
    if facts_dir.is_dir():
        for p in sorted(facts_dir.rglob("*")):
            if p.is_file() and p.suffix in _MATTER_ROOT_YAML_MD:
                sig.append((str(p.relative_to(root)), p.stat().st_mtime_ns))

    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        if not (d / "事项.yaml").is_file():
            continue
        for p in sorted(d.iterdir()):
            if p.is_file() and p.suffix in _MATTER_ROOT_YAML_MD:
                sig.append((str(p.relative_to(root)), p.stat().st_mtime_ns))
        for sub_name in _MATTER_SUBDIRS:
            sub = d / sub_name
            if sub.is_dir():
                for p in sorted(sub.rglob("*")):
                    if p.is_file() and p.suffix in _MATTER_ROOT_YAML_MD:
                        sig.append((str(p.relative_to(root)), p.stat().st_mtime_ns))
    return tuple(sig)


def get_world(root: Path, demo: bool = False) -> World:
    """线程安全的带缓存加载：TTL 内直接复用；过期后检查源文件签名，没变就续期复用；缓存键包含 demo 模式。"""
    cache_key = (str(root.resolve()), bool(demo))
    with _cache_lock:
        now = time.monotonic()
        hit = _cache.get(cache_key)
        if hit and (now - hit[0]) < WORLD_CACHE_TTL_S:
            return hit[2]
        sig = signature(root)
        if hit and hit[1] == sig:
            _cache[cache_key] = (now, sig, hit[2])
            return hit[2]
        w = load_world(root, demo)
        _cache[cache_key] = (now, sig, w)
        return w
