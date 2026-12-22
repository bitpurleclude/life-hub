# -*- coding: utf-8 -*-
"""选车情报雷达执行引擎：DeepSeek 官方联网检索客户端、双模式巡检编排、Webhook 推送与轻量调度器。"""
from __future__ import annotations

import json
import logging
import re
import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import Any, Callable, Literal

from lifehub.core.radar import (
    CATEGORY_LABELS,
    RADAR_CATEGORIES,
    RADAR_CONFIDENCES,
    RADAR_IMPACTS,
    build_sanitized_context,
    compute_fingerprint,
    compute_next_run,
)
from lifehub.infra.llm import (
    DeepSeekClient,
    LLMCallResult,
    LLMClientError,
    ModelTurnResult,
    estimate_cost_cny,
    extract_json_object,
)
from lifehub.infra.notify import sanitize_http_url, send_webhook
from lifehub.infra.scheduler import IntervalScheduler
from lifehub.infra.time import SHANGHAI_TZ
from lifehub.settings import Settings
from lifehub.sources import CarRadarDefaults, World, get_world
from lifehub.state import StateStore

logger = logging.getLogger("lifehub.radar")

RadarMode = Literal["routine", "monthly"]
RadarTrigger = Literal["scheduled", "manual", "ingest", "cli"]

ALLOWED_PATCH_KEYS = {
    "new_price_yuan",
    "guide_price_yuan",
    "cash_discount_yuan",
    "trade_in_bonus_yuan",
    "adas_voucher_yuan",
    "zero_interest_months",
    "zero_interest_cap_yuan",
    "promo_fee_rate",
    "min_down_payment_yuan",
    "valid_until",
    "model_monthly_sales",
    "brand_monthly_sales",
    "sales_month",
    "suggested_status",
    "powertrain_kind",
    "adas_desc",
    "launch_window",
}

MAX_DAILY_RUNS = 12


class RadarError(LLMClientError):
    """雷达执行过程中的业务或接口异常。"""


class DeepSeekRadarClient(DeepSeekClient):
    """调用 DeepSeek 官方 API（复用公共 DeepSeekClient，异常映射为 RadarError）。"""

    def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str,
        thinking: bool = False,
        timeout_seconds: int = 120,
    ) -> LLMCallResult:
        try:
            return super().complete(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model=model,
                thinking=thinking,
                timeout_seconds=timeout_seconds,
            )
        except LLMClientError as exc:
            raise RadarError(str(exc)) from exc


_sanitize_url = sanitize_http_url


def _sanitize_date_str(val: Any) -> str | None:
    if not isinstance(val, str):
        return None
    m = re.search(r"(\d{4}-\d{2}-\d{2})", val.strip())
    return m.group(1) if m else None


def normalize_radar_items(
    raw_items: list[dict[str, Any]],
    *,
    world: World,
    mode: RadarMode,
    run_id: str | None = None,
    discovered_at: str | None = None,
) -> list[dict[str, Any]]:
    """把 AI 输出或外部 ingest 的原始条目规范化、校验 ID/URL/补丁并生成去重指纹。"""
    car_ids = {c.id: c for c in world.cars}
    brand_ids = {b.id: b for b in world.brands}
    car_name_to_id = {c.name.lower(): c.id for c in world.cars}
    brand_name_to_id = {b.name.lower(): b.id for b in world.brands}
    now_iso = discovered_at or datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")

    out: list[dict[str, Any]] = []
    seen_fp: set[str] = set()
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        title = str(raw.get("title") or "").strip()[:160]
        summary = str(raw.get("summary") or "").strip()[:1000]
        if not title or not summary:
            continue

        cat = str(raw.get("category") or "promo").strip().lower()
        if cat not in RADAR_CATEGORIES:
            cat = "promo"
        impact = str(raw.get("impact") or "medium").strip().lower()
        if impact not in RADAR_IMPACTS:
            impact = "medium"
        confidence = str(raw.get("confidence") or "medium").strip().lower()
        if confidence not in RADAR_CONFIDENCES:
            confidence = "medium"

        car_id_raw = str(raw.get("car_id") or raw.get("carId") or "").strip()
        brand_id_raw = str(raw.get("brand_id") or raw.get("brandId") or "").strip()
        entity_name = str(raw.get("entity_name") or raw.get("entityName") or "").strip()[:80]

        car_id: str | None = car_id_raw if car_id_raw in car_ids else None
        if car_id is None and entity_name.lower() in car_name_to_id:
            car_id = car_name_to_id[entity_name.lower()]

        brand_id: str | None = brand_id_raw if brand_id_raw in brand_ids else None
        if brand_id is None and car_id is not None:
            brand_id = car_ids[car_id].brand_id
        if brand_id is None and entity_name.lower() in brand_name_to_id:
            brand_id = brand_name_to_id[entity_name.lower()]

        if not entity_name:
            if car_id and car_id in car_ids:
                entity_name = car_ids[car_id].name
            elif brand_id and brand_id in brand_ids:
                entity_name = brand_ids[brand_id].name

        # 规范化结构化补丁
        raw_patch = raw.get("patch") if isinstance(raw.get("patch"), dict) else {}
        patch: dict[str, Any] = {}
        for k, v in raw_patch.items():
            if k not in ALLOWED_PATCH_KEYS or v is None or v == "":
                continue
            if k in {
                "new_price_yuan",
                "guide_price_yuan",
                "cash_discount_yuan",
                "trade_in_bonus_yuan",
                "adas_voucher_yuan",
                "zero_interest_cap_yuan",
                "min_down_payment_yuan",
            }:
                try:
                    num = float(v)
                    if num >= 0:
                        patch[k] = round(num)
                except (TypeError, ValueError):
                    continue
            elif k in {"zero_interest_months", "model_monthly_sales", "brand_monthly_sales"}:
                try:
                    num_i = int(round(float(v)))
                    if num_i >= 0:
                        patch[k] = num_i
                except (TypeError, ValueError):
                    continue
            elif k == "promo_fee_rate":
                try:
                    rate = float(v)
                    if 0 <= rate <= 0.3:
                        patch[k] = round(rate, 5)
                except (TypeError, ValueError):
                    continue
            elif k == "valid_until":
                d_str = _sanitize_date_str(v)
                if d_str:
                    patch[k] = d_str
            else:
                patch[k] = str(v).strip()[:120]

        # 规范化信源列表
        raw_sources = raw.get("sources") if isinstance(raw.get("sources"), list) else []
        sources: list[dict[str, str]] = []
        for s in raw_sources[:6]:
            if not isinstance(s, dict):
                continue
            clean_url = _sanitize_url(s.get("url"))
            if not clean_url:
                continue
            tier = str(s.get("tier") or "media").strip().lower()
            if tier not in {"official", "authority", "media", "community"}:
                tier = "media"
            entry: dict[str, str] = {
                "title": str(s.get("title") or "来源链接").strip()[:120],
                "url": clean_url,
                "tier": tier,
            }
            pub = _sanitize_date_str(s.get("publishedAt") or s.get("published_at"))
            if pub:
                entry["publishedAt"] = pub
            sources.append(entry)

        published_at = _sanitize_date_str(raw.get("published_at") or raw.get("publishedAt"))
        if not published_at and sources and sources[0].get("publishedAt"):
            published_at = sources[0]["publishedAt"]

        fp = compute_fingerprint(
            category=cat,
            car_id=car_id,
            brand_id=brand_id,
            title=title,
            primary_url=sources[0]["url"] if sources else None,
            published_at=published_at,
        )
        if fp in seen_fp:
            continue
        seen_fp.add(fp)

        out.append({
            "id": f"radar-{uuid.uuid4().hex[:12]}",
            "fingerprint": fp,
            "run_id": run_id,
            "mode": mode,
            "category": cat,
            "impact": impact,
            "confidence": confidence,
            "car_id": car_id,
            "brand_id": brand_id,
            "entity_name": entity_name,
            "title": title,
            "summary": summary,
            "action_hint": str(raw.get("action_hint") or raw.get("actionHint") or "").strip()[:300],
            "patch": patch,
            "sources": sources,
            "published_at": published_at,
            "discovered_at": now_iso,
            "status": "unread",
        })
    return out


SYSTEM_PROMPT = """你是用户的「私人购车情报雷达分析师」。你的任务是通过联网搜索，为用户的选车决策筛选**真实、可核验、去水分、有决策价值**的最新动态。

严格纪律：
1. **去水拆解**：车企宣传常写“至高优惠5万”，你必须区分真现金直降（cash_discount_yuan）、置换补贴（trade_in_bonus_yuan）、智驾包抵扣（adas_voucher_yuan）、免息期数（zero_interest_months）与免息限额（zero_interest_cap_yuan），严禁把选配券或置换打包当成现金直降！
2. **严禁张冠李戴**：核对动力形式（纯电 bev / 插混 phev / 增程 reev）与智驾版本（如非乾崑引流价 vs 乾崑激光雷达版），若不确定必须把 confidence 标为 low 并在 action_hint 注明需到店核实。
3. **只报有价值的新信息**：忽略纯水文、公关软文、与价格带/五座纯电主线无关的超豪华或商用车型；不要重复“近期已入库情报”里已经记录过的同一事件。
4. **必须附真实来源链接**：每条情报的 sources 须填写你检索到的真实 HTTP/HTTPS URL，并标注可信度 tier（official 官网官微 / authority 工信部或商务局或乘联会 / media 主流汽车或科技媒体 / community 社区实测）。
5. **只输出合法 JSON**（不要输出多余解释），结构如下：
{
  "summary": "20-120字本轮检索核心结论",
  "items": [
    {
      "category": "new_model | finance | promo | policy | sales | risk | revival",
      "impact": "high | medium | low",
      "confidence": "high | medium | low",
      "car_id": "匹配上下文 cars[].id，若为全新车或政策则填 null",
      "brand_id": "匹配上下文 brands[].id，若无则填 null",
      "entity_name": "车型名/品牌名/政策名",
      "title": "不超过48字的精准标题",
      "summary": "80-220字事实摘要，写清时间、具体条件、门槛与变化",
      "action_hint": "一句话建议（例如：核实门店后更新车选.yaml / 加入watch待上市 / 注意到期续期）",
      "published_at": "YYYY-MM-DD",
      "patch": {
        "new_price_yuan": null,
        "guide_price_yuan": null,
        "cash_discount_yuan": null,
        "trade_in_bonus_yuan": null,
        "adas_voucher_yuan": null,
        "zero_interest_months": null,
        "zero_interest_cap_yuan": null,
        "promo_fee_rate": null,
        "min_down_payment_yuan": null,
        "valid_until": null,
        "model_monthly_sales": null,
        "brand_monthly_sales": null,
        "sales_month": null,
        "suggested_status": null,
        "powertrain_kind": null,
        "adas_desc": null,
        "launch_window": null
      },
      "sources": [
        {"title": "来源标题", "url": "https://...", "tier": "official | authority | media | community", "publishedAt": "YYYY-MM-DD"}
      ]
    }
  ]
}
金额单位一律为**元**（如 19.79万 写 197900），费率用小数（如 1.8% 写 0.018）。patch 中未涉及的字段可省略或填 null。若本轮无高价值新动态，items 返回空数组 []。"""


def _build_pass_specs(
    mode: RadarMode,
    lookback_days: int,
    *,
    defaults: CarRadarDefaults | None = None,
) -> list[tuple[str, str]]:
    cfg = defaults or CarRadarDefaults()
    region_label = f"所在地区（{cfg.region}）" if cfg.region else "所在地区"
    profile_hint = f"（{cfg.target_profile}）" if cfg.target_profile else "（见上下文中的目标画像与预算区间）"
    if mode == "routine":
        return [
            (
                "金融政策与优惠补贴",
                f"请重点检索最近 {lookback_days} 天内：1）候选品牌与车型的最新金融政策（0息/低息调整、免息额度、即将到期政策的续期或变更）；"
                "2）真现金直降、限时权益价、老款清库价、智驾高阶包抵扣变动；"
                f"3）国家以旧换新政策与{region_label}最新购车补贴、消费券或购置税动态。"
                "最多返回 6 条高价值去重情报。",
            ),
            (
                "新车变种与避坑异动",
                f"请重点检索最近 {lookback_days} 天内：1）符合画像{profile_hint}的新上市车型、工信部申报新车、静默改款或新配置变种；"
                "2）已出局车型（status=out）是否出现大降价或强0息的复活信号；"
                "3）候选车型的智驾 OTA 推送进展/跳票、重大召回或停产预警。"
                "最多返回 6 条高价值去重情报。",
            ),
        ]
    return [
        (
            "月度销量与存续红线全量盘点",
            f"【每月大更新 · 1/4】请深度检索最近 {lookback_days} 天发布的乘联会/懂车帝/盖世汽车最新完整月份上险或交付销量："
            "逐一核对主推(main)、红线预警(danger)及重点备选(alt)车型（以及其品牌）的最新单月销量，对比库内 sales_month 与红线阈值（单车1500高危/5000安全、品牌3000预警），"
            "仅回报有明显变化或首次拿到完整交付月数据的车型/品牌（category=sales），务必填写 patch.model_monthly_sales / brand_monthly_sales / sales_month。",
        ),
        (
            "全量扫新车与新变种",
            f"【每月大更新 · 2/4】请深度扫描最近 {lookback_days} 天全「界/境/乾崑/华为星驰」合作车企及主流新能源大厂（比亚迪、零跑、上汽/名爵、吉利/极氪、小鹏等）："
            "筛出 10-25 万级五座纯电（或极高性价比激光雷达纯电）新上市、工信部申报、年度改款、新增配置变种（category=new_model），"
            "核对是否真纯电与真实智驾硬件，给出预计价格 patch.new_price_yuan、launch_window 与 suggested_status（watch/alt）。",
        ),
        (
            "存量价格金融全量体检与出局复活",
            f"【每月大更新 · 3/4】请深度核对库内所有非出局车型的最新终端成交价、官降、限时权益与0息金融政策（尤其排查 valid_until 临期或已过期项是否续期/缩水）；"
            "同时检查 status=out 的出局车是否因大幅官降或5年0息满足复活条件（category=revival）。"
            "所有优惠须拆清 cash_discount_yuan / zero_interest_months / zero_interest_cap_yuan / valid_until。",
        ),
        (
            "国补地方政策与OTA避坑深度核查",
            f"【每月大更新 · 4/4】请深度核查最近 {lookback_days} 天：1）2026年底国补资金余额与2027年以旧换新国补/省补/地方购车券及新能源购置税最新口径（category=policy）；"
            "2）候选车型的华为 ADS 5/5.x/星驰 OTA 实际推送状态、硬件不可跨档升级、维保停产或改款背刺风险（category=risk）。",
        ),
    ]


def send_webhook_notification(webhook_url: str, *, title: str, lines: list[str]) -> bool:
    """可选高优情报 Webhook 通知（委托公共 infra.notify.send_webhook），失败只记日志不抛错。"""
    return send_webhook(webhook_url, title=title, lines=lines, event="life_hub.car_radar")


class CarRadarRunner:
    """负责执行单次常规/月度巡检，管理并发锁、去重入库与状态记录。"""

    def __init__(
        self,
        *,
        settings: Settings,
        store: StateStore,
        client_factory: Callable[[Settings], DeepSeekRadarClient] | None = None,
        agent_store: Any | None = None,
    ):
        self.settings = settings
        self.store = store
        self.agent_store = agent_store
        self._custom_client_factory = client_factory
        self._client_factory = client_factory or self._default_client
        self._run_lock = threading.Lock()
        self._submit_lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="car-radar")
        self._active_future: Future[None] | None = None
        self._active_run_id: str | None = None
        self._active_mode: RadarMode | None = None

    def shutdown(self, *, wait: bool = False) -> None:
        """优雅关闭后台雷达执行线程池。"""
        self._executor.shutdown(wait=wait, cancel_futures=not wait)

    def _check_budget(self, today_iso: str) -> None:
        if self.agent_store is None:
            return
        summary = self.agent_store.budget_summary(today_iso=today_iso)
        day_cost = float(summary["today"]["est_cost_cny"])
        mon_cost = float(summary["month"]["est_cost_cny"])
        if self.settings.agent_daily_budget_cny > 0 and day_cost >= self.settings.agent_daily_budget_cny:
            raise RadarError(
                f"已触发每日预算熔断（当日估算 {day_cost:.4f} 元 >= 上限 {self.settings.agent_daily_budget_cny:.2f} 元）"
            )
        if self.settings.agent_monthly_budget_cny > 0 and mon_cost >= self.settings.agent_monthly_budget_cny:
            raise RadarError(
                f"已触发每月预算熔断（当月估算 {mon_cost:.4f} 元 >= 上限 {self.settings.agent_monthly_budget_cny:.2f} 元）"
            )

    @staticmethod
    def _default_client(s: Settings) -> DeepSeekRadarClient:
        if not s.deepseek_api_key:
            raise RadarError("服务端尚未配置 LIFEHUB_DEEPSEEK_API_KEY，无法在线发起 DeepSeek 联网检索")
        return DeepSeekRadarClient(
            api_key=s.deepseek_api_key,
            base_url=s.deepseek_base_url,
            web_tools=s.deepseek_web_tools,
        )

    @property
    def is_running(self) -> bool:
        return self._active_run_id is not None

    @property
    def active_run_id(self) -> str | None:
        return self._active_run_id

    @property
    def active_mode(self) -> RadarMode | None:
        return self._active_mode

    @property
    def api_configured(self) -> bool:
        return bool(self.settings.deepseek_api_key)

    def effective_config(self, world: World) -> dict[str, Any]:
        saved = self.store.get_radar_config()
        defaults = world.car_radar_config or CarRadarDefaults()
        if saved is not None:
            return saved
        return {
            "enabled": True,
            "routine_interval_days": defaults.routine_interval_days,
            "routine_run_time": defaults.routine_run_time,
            "monthly_enabled": defaults.monthly_enabled,
            "monthly_day": defaults.monthly_day,
            "monthly_run_time": defaults.monthly_run_time,
            "custom_focus": "",
            "webhook_url": "",
            "updated_at": None,
        }

    def run_sync(
        self,
        world: World,
        *,
        mode: RadarMode = "routine",
        trigger: RadarTrigger = "manual",
        dry_run: bool = False,
        existing_run_id: str | None = None,
    ) -> dict[str, Any]:
        """同步执行一次完整巡检（供 CLI、后台线程与单元测试调用）。"""
        acquired = self._run_lock.acquire(blocking=False)
        if not acquired:
            raise RadarError(f"当前已有巡检任务（{self._active_run_id}）正在运行，请稍候")

        run_id = existing_run_id or f"run-{datetime.now(SHANGHAI_TZ).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
        model = (
            self.settings.deepseek_model_monthly
            if mode == "monthly"
            else self.settings.deepseek_model_routine
        )
        thinking = mode == "monthly"
        model_label = f"{model} (thinking)" if thinking else model
        now_dt = datetime.now(SHANGHAI_TZ)
        today_iso = now_dt.date().isoformat()
        started_iso = now_dt.isoformat(timespec="seconds")

        # 单日调用熔断与统一预算检查（CLI dry_run 不计）
        if not dry_run:
            day_start = now_dt.replace(hour=0, minute=0, second=0, microsecond=0).isoformat(timespec="seconds")
            if self.store.count_radar_runs_since(day_start) >= MAX_DAILY_RUNS:
                self._run_lock.release()
                raise RadarError(f"今日在线检索已达安全上限（{MAX_DAILY_RUNS} 次），请明日再试")
            try:
                self._check_budget(today_iso)
            except RadarError:
                self._run_lock.release()
                raise

        self._active_run_id = run_id
        self._active_mode = mode
        if not dry_run and existing_run_id is None:
            self.store.create_radar_run(
                run_id=run_id,
                mode=mode,
                trigger=trigger,
                model=model_label,
                started_at=started_iso,
            )

        try:
            recorded_by_client = False
            if self._custom_client_factory is not None:
                client = self._custom_client_factory(self.settings)
            else:
                if not self.settings.deepseek_api_key:
                    raise RadarError("服务端尚未配置 LIFEHUB_DEEPSEEK_API_KEY，无法在线发起 DeepSeek 联网检索")

                def _record_usage(turn: ModelTurnResult) -> None:
                    if self.agent_store is not None:
                        self.agent_store.record_budget_usage(
                            model_id=turn.model or model,
                            task_type="car_radar",
                            input_tokens=turn.input_tokens,
                            cached_input_tokens=turn.cached_input_tokens,
                            output_tokens=turn.output_tokens,
                            est_cost_cny=turn.est_cost_cny,
                            usage_date=today_iso,
                        )

                client = DeepSeekRadarClient(
                    api_key=self.settings.deepseek_api_key,
                    base_url=self.settings.deepseek_base_url,
                    web_tools=self.settings.deepseek_web_tools,
                    usage_recorder=_record_usage if self.agent_store is not None else None,
                    budget_checker=(lambda: self._check_budget(today_iso)) if self.agent_store is not None else None,
                )
                recorded_by_client = self.agent_store is not None
            cfg = self.effective_config(world)
            defaults = world.car_radar_config or CarRadarDefaults()
            lookback = defaults.lookback_days_monthly if mode == "monthly" else defaults.lookback_days_routine
            ctx = build_sanitized_context(world, custom_focus=str(cfg.get("custom_focus") or ""), today=now_dt.date())
            recent = self.store.recent_radar_titles(limit=40)

            pass_specs = _build_pass_specs(mode, lookback, defaults=defaults)
            all_raw_items: list[dict[str, Any]] = []
            summaries: list[str] = []
            total_prompt_tokens = 0
            total_completion_tokens = 0

            for pass_name, instruction in pass_specs:
                user_prompt = (
                    f"【本轮检索任务：{pass_name}】\n"
                    f"{instruction}\n\n"
                    f"【选车脱敏上下文（JSON）】\n{json.dumps(ctx, ensure_ascii=False)}\n\n"
                    f"【近30天已入库情报（避免重复上报）】\n{json.dumps(recent, ensure_ascii=False)}"
                )
                res = client.complete(
                    system_prompt=SYSTEM_PROMPT,
                    user_prompt=user_prompt,
                    model=model,
                    thinking=thinking,
                    timeout_seconds=240 if thinking else 120,
                )
                if self.agent_store is not None and not recorded_by_client:
                    cached_tok = int(getattr(res, "cached_tokens", 0) or 0)
                    est_cost = float(getattr(res, "est_cost_cny", 0.0) or 0.0)
                    if est_cost == 0.0 and (res.prompt_tokens or res.completion_tokens):
                        est_cost = estimate_cost_cny(
                            input_tokens=res.prompt_tokens,
                            cached_input_tokens=cached_tok,
                            output_tokens=res.completion_tokens,
                            is_local=False,
                        )
                    self.agent_store.record_budget_usage(
                        model_id=res.model or model,
                        task_type="car_radar",
                        input_tokens=res.prompt_tokens,
                        cached_input_tokens=cached_tok,
                        output_tokens=res.completion_tokens,
                        est_cost_cny=est_cost,
                        usage_date=today_iso,
                    )
                total_prompt_tokens += res.prompt_tokens
                total_completion_tokens += res.completion_tokens
                parsed = extract_json_object(res.content)
                if parsed.get("summary"):
                    summaries.append(f"[{pass_name}] {str(parsed['summary']).strip()}")
                items = parsed.get("items")
                if isinstance(items, list):
                    all_raw_items.extend(items)

            normalized = normalize_radar_items(
                all_raw_items,
                world=world,
                mode=mode,
                run_id=run_id,
                discovered_at=datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds"),
            )
            combined_summary = " ".join(summaries)[:800] or f"完成{'每月大更新' if mode == 'monthly' else '常规巡检'}，解析 {len(normalized)} 条情报。"

            if dry_run:
                return {
                    "run_id": run_id,
                    "mode": mode,
                    "status": "completed",
                    "fetched_count": len(normalized),
                    "inserted_count": len(normalized),
                    "deduped_count": 0,
                    "prompt_tokens": total_prompt_tokens,
                    "completion_tokens": total_completion_tokens,
                    "summary": combined_summary,
                    "items": normalized,
                }

            inserted, deduped, inserted_ids = self.store.upsert_radar_items(
                normalized,
                run_id=run_id,
                discovered_at=datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds"),
            )
            finished = self.store.finish_radar_run(
                run_id,
                status="completed",
                finished_at=datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds"),
                fetched_count=len(normalized),
                inserted_count=inserted,
                deduped_count=deduped,
                prompt_tokens=total_prompt_tokens,
                completion_tokens=total_completion_tokens,
                summary=combined_summary,
            )

            # 可选 Webhook：仅在新增高优情报或月度大更新有新条目时推送，绝不含个人财务数字
            webhook = str(cfg.get("webhook_url") or "").strip() or (self.settings.radar_webhook_url or "")
            if webhook and inserted_ids:
                new_items = [x for x in normalized if x["id"] in set(inserted_ids)]
                high_items = [x for x in new_items if x["impact"] == "high"]
                notify_items = high_items if mode == "routine" else (high_items or new_items[:5])
                if notify_items:
                    title = (
                        f"life-hub 选车{'每月大更新' if mode == 'monthly' else '车市雷达'}：新增 {len(notify_items)} 条重点情报"
                    )
                    lines = [
                        f"- [{CATEGORY_LABELS.get(x['category'], x['category'])}] {x['title']}"
                        for x in notify_items[:6]
                    ]
                    if combined_summary:
                        lines.append(f"\n摘要：{combined_summary[:200]}")
                    send_webhook_notification(webhook, title=title, lines=lines)

            return finished or {"id": run_id, "status": "completed"}

        except Exception as exc:
            err_text = str(exc)[:600]
            logger.warning("选车雷达巡检失败 [run_id=%s mode=%s]: %s", run_id, mode, err_text)
            if not dry_run:
                self.store.finish_radar_run(
                    run_id,
                    status="failed",
                    finished_at=datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds"),
                    error=err_text,
                )
            raise
        finally:
            self._active_run_id = None
            self._active_mode = None
            self._run_lock.release()

    def start_background(
        self,
        world: World,
        *,
        mode: RadarMode = "routine",
        trigger: RadarTrigger = "manual",
    ) -> dict[str, Any]:
        """异步触发巡检（用于网页端点击“立即检索”），立即返回运行记录。"""
        with self._submit_lock:
            if self.is_running or (self._active_future is not None and not self._active_future.done()):
                raise RadarError(f"当前已有巡检任务（{self._active_run_id or 'queued'}）正在运行，请稍候")
            if not self.api_configured:
                raise RadarError("服务端尚未配置 LIFEHUB_DEEPSEEK_API_KEY，请先在环境变量中配置后再触发在线检索")

            now_dt = datetime.now(SHANGHAI_TZ)
            day_start = now_dt.replace(hour=0, minute=0, second=0, microsecond=0).isoformat(timespec="seconds")
            if self.store.count_radar_runs_since(day_start) >= MAX_DAILY_RUNS:
                raise RadarError(f"今日在线检索已达安全上限（{MAX_DAILY_RUNS} 次），请明日再试")
            self._check_budget(now_dt.date().isoformat())

            run_id = f"run-{now_dt.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
            model = (
                self.settings.deepseek_model_monthly
                if mode == "monthly"
                else self.settings.deepseek_model_routine
            )
            model_label = f"{model} (thinking)" if mode == "monthly" else model
            rec = self.store.create_radar_run(
                run_id=run_id,
                mode=mode,
                trigger=trigger,
                model=model_label,
                started_at=now_dt.isoformat(timespec="seconds"),
            )

            def _worker() -> None:
                try:
                    self.run_sync(world, mode=mode, trigger=trigger, existing_run_id=run_id)
                except Exception:
                    # 失败状态已由 run_sync 写入数据库
                    pass

            self._active_future = self._executor.submit(_worker)
            return rec


class CarRadarScheduler(IntervalScheduler):
    """进程内轻量定时调度器：读取 state.db 动态配置，网页改周期后立即热生效，零外部依赖。"""

    def __init__(self, *, settings: Settings, store: StateStore, runner: CarRadarRunner, tick_seconds: int = 30):
        super().__init__(name="car-radar-scheduler", tick_seconds=tick_seconds, logger=logger)
        self.settings = settings
        self.store = store
        self.runner = runner

    def _should_start(self) -> bool:
        return not self.settings.demo and bool(self.settings.radar_scheduler_enabled)

    def _on_started(self) -> None:
        logger.info("选车情报雷达定时调度器已启动（tick=%ss）", self.tick_seconds)

    def tick_once(self, *, now: datetime | None = None) -> str | None:
        """检查当前是否到达常规或月度巡检时间；命中则触发一次巡检并返回触发模式。"""
        if not self.runner.api_configured or self.runner.is_running:
            return None
        w = get_world(self.settings.data_root, self.settings.demo)
        cfg = self.runner.effective_config(w)
        last_r = self.store.latest_radar_run(mode="routine", status="completed")
        last_m = self.store.latest_radar_run(mode="monthly", status="completed")
        sched = compute_next_run(
            enabled=bool(cfg["enabled"]),
            routine_interval_days=int(cfg["routine_interval_days"]),
            routine_run_time=str(cfg["routine_run_time"]),
            monthly_enabled=bool(cfg["monthly_enabled"]),
            monthly_day=int(cfg["monthly_day"]),
            monthly_run_time=str(cfg["monthly_run_time"]),
            last_routine_at=last_r["started_at"] if last_r else None,
            last_monthly_at=last_m["started_at"] if last_m else None,
            now=now,
        )
        # 若刚失败过，至少冷却 60 分钟避免死循环刷 API
        latest_any = self.store.latest_radar_run()
        if latest_any and latest_any.get("status") == "failed":
            now_dt = now or datetime.now(SHANGHAI_TZ)
            try:
                fail_dt = datetime.fromisoformat(str(latest_any["started_at"]))
                if fail_dt.tzinfo is None:
                    fail_dt = fail_dt.replace(tzinfo=SHANGHAI_TZ)
                if now_dt - fail_dt < timedelta(minutes=60):
                    return None
            except ValueError:
                pass

        if sched.monthly_due:
            self.runner.start_background(w, mode="monthly", trigger="scheduled")
            return "monthly"
        if sched.routine_due:
            self.runner.start_background(w, mode="routine", trigger="scheduled")
            return "routine"
        return None
