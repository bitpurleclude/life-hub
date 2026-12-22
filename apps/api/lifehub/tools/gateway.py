# -*- coding: utf-8 -*-
"""Unified Tool Gateway：权限门禁 -> 幂等 -> L2/L3 缓存 + Singleflight + SWR -> DLP 脱敏 -> 审计日志。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any

from lifehub.cache.singleflight import Singleflight
from lifehub.tools.privacy import OutboundDLPFilter
from lifehub.tools.registry import ToolContext, ToolRegistry, ToolSpec


class ToolExecutionError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class ToolExecutionResult:
    tool_name: str
    tier: str
    privacy_level: str
    data: dict[str, Any]
    cache_outcome: str
    spilled: bool = False
    ref_id: str | None = None
    dlp_redactions: int = 0
    epoch_digest: str = ""
    latency_ms: int = 0
    ui_invalidate_domains: list[str] = field(default_factory=list)


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _args_hash(args: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical_json(args).encode("utf-8")).hexdigest()[:16]


def _validate_required(spec: ToolSpec, args: dict[str, Any]) -> None:
    required = spec.input_schema.get("required") or []
    missing = [k for k in required if k not in args or args[k] is None]
    if missing:
        raise ToolExecutionError("invalid_arguments", f"工具 {spec.name} 缺少必填参数：{', '.join(missing)}")


class ToolGateway:
    """所有 Agent 与 MCP 工具调用的唯一执行网关。"""

    def __init__(self, registry: ToolRegistry, *, singleflight: Singleflight | None = None) -> None:
        self.registry = registry
        self.sf = singleflight or Singleflight()
        self._swr_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="lifehub-swr")

    def shutdown(self, *, wait: bool = False) -> None:
        """优雅关闭后台 SWR 刷新线程池。"""
        self._swr_executor.shutdown(wait=wait, cancel_futures=True)

    def execute(
        self,
        name: str,
        raw_args: dict[str, Any] | None,
        *,
        ctx: ToolContext,
        idempotency_key: str | None = None,
        force_probe: bool = False,
    ) -> ToolExecutionResult:
        t0 = time.perf_counter()
        spec = self.registry.get(name)
        if spec is None:
            raise ToolExecutionError("unknown_tool", f"未知工具：{name}")

        args = dict(raw_args or {})
        eff_idemp = idempotency_key or (
            str(args.pop("idempotency_key")).strip() if args.get("idempotency_key") else None
        )
        args_redacted, _ = OutboundDLPFilter.redact_value(args)

        if ctx.readonly_mode and spec.tier != "T0":
            err_msg = f"当前通道处于只读模式，拒绝执行 {spec.tier} 工具 {spec.name}"
            self._audit(ctx, spec, args_redacted, "denied", False, 0, "", t0, "denied", err_msg)
            raise ToolExecutionError("readonly_denied", err_msg)

        try:
            _validate_required(spec, args)
        except ToolExecutionError as exc:
            self._audit(ctx, spec, args_redacted, "bypass", False, 0, "", t0, "error", exc.message)
            raise

        ahash = _args_hash(args)

        # ---- 1. MUTATION (T1 / T2)：走 24h 幂等防重放，不缓存读取结果
        if spec.cache_policy == "MUTATION":
            if eff_idemp:
                existing = ctx.cache.get_idempotency(eff_idemp)
                if existing is not None:
                    if existing["tool_name"] != spec.name or existing["args_hash"] != ahash:
                        msg = f"幂等键 {eff_idemp} 已被其他工具或参数占用"
                        self._audit(ctx, spec, args_redacted, "bypass", False, 0, "", t0, "error", msg)
                        raise ToolExecutionError("idempotency_conflict", msg)
                    ctx.cache.record_metric("L3_IDEMP", hit=True)
                    latency_ms = int((time.perf_counter() - t0) * 1000)
                    self._audit(ctx, spec, args_redacted, "idemp_replay", False, 0, "", t0, "ok", "")
                    return ToolExecutionResult(
                        tool_name=spec.name,
                        tier=spec.tier,
                        privacy_level=spec.privacy_level,
                        data=existing["response"],
                        cache_outcome="idemp_replay",
                        latency_ms=latency_ms,
                        ui_invalidate_domains=list(spec.ui_invalidate_domains),
                    )
            try:
                raw_out = spec.handler(ctx, args)
                redacted_out, dlp_cnt = OutboundDLPFilter.redact_value(raw_out)
                if eff_idemp:
                    ctx.cache.put_idempotency(
                        idempotency_key=eff_idemp,
                        tool_name=spec.name,
                        args_hash=ahash,
                        status="succeeded",
                        response=redacted_out,
                    )
                latency_ms = int((time.perf_counter() - t0) * 1000)
                self._audit(ctx, spec, args_redacted, "bypass", False, dlp_cnt, "", t0, "ok", "")
                return ToolExecutionResult(
                    tool_name=spec.name,
                    tier=spec.tier,
                    privacy_level=spec.privacy_level,
                    data=redacted_out,
                    cache_outcome="bypass",
                    dlp_redactions=dlp_cnt,
                    latency_ms=latency_ms,
                    ui_invalidate_domains=list(spec.ui_invalidate_domains),
                )
            except ToolExecutionError as exc:
                self._audit(ctx, spec, args_redacted, "bypass", False, 0, "", t0, "error", exc.message)
                raise
            except Exception as exc:
                self._audit(ctx, spec, args_redacted, "bypass", False, 0, "", t0, "error", str(exc))
                raise ToolExecutionError("tool_failed", f"工具 {spec.name} 执行失败：{exc}") from exc

        # ---- 2. NONE（如 inspect_spillover_ref 直接读溢出 blob）
        if spec.cache_policy == "NONE":
            try:
                raw_out = spec.handler(ctx, args)
                redacted_out, dlp_cnt = OutboundDLPFilter.redact_value(raw_out)
                latency_ms = int((time.perf_counter() - t0) * 1000)
                self._audit(ctx, spec, args_redacted, "bypass", False, dlp_cnt, "", t0, "ok", "")
                return ToolExecutionResult(
                    tool_name=spec.name,
                    tier=spec.tier,
                    privacy_level=spec.privacy_level,
                    data=redacted_out,
                    cache_outcome="bypass",
                    dlp_redactions=dlp_cnt,
                    latency_ms=latency_ms,
                )
            except ToolExecutionError as exc:
                self._audit(ctx, spec, args_redacted, "bypass", False, 0, "", t0, "error", exc.message)
                raise
            except Exception as exc:
                self._audit(ctx, spec, args_redacted, "bypass", False, 0, "", t0, "error", str(exc))
                raise ToolExecutionError("tool_failed", f"工具 {spec.name} 执行失败：{exc}") from exc

        # ---- 3. DOMAIN_READ / EXTERNAL_FETCH：Epoch 键控 + Singleflight + SWR
        if spec.epoch_deps:
            epoch_digest, _ = ctx.epoch_bus.digest(spec.epoch_deps, force_probe=force_probe)
        else:
            epoch_digest = "static"
        today_key = ctx.today().isoformat()
        cache_key = f"tool:{spec.name}:{ahash}:{today_key}:{epoch_digest}"

        cached, state = ctx.cache.get_tool_result(cache_key)
        if cached is not None and state in {"hit", "stale"}:
            if state == "hit":
                ctx.cache.record_metric("L3_TOOL", hit=True)
                outcome = "l3_hit"
            else:
                ctx.cache.record_metric("L3_TOOL", stale_hit=True)
                outcome = "l3_stale"
                # 后台异步 SWR 刷新
                self._spawn_swr_refresh(spec, args, ctx, cache_key, ahash, epoch_digest)
            data = cached["result"]
            spilled = bool(data.get("spilled"))
            latency_ms = int((time.perf_counter() - t0) * 1000)
            self._audit(ctx, spec, args_redacted, outcome, spilled, 0, epoch_digest, t0, "ok", "")
            return ToolExecutionResult(
                tool_name=spec.name,
                tier=spec.tier,
                privacy_level=spec.privacy_level,
                data=data,
                cache_outcome=outcome,
                spilled=spilled,
                ref_id=cached.get("ref_id"),
                epoch_digest=epoch_digest,
                latency_ms=latency_ms,
            )

        def _compute() -> tuple[dict[str, Any], int, str | None]:
            raw_out = spec.handler(ctx, args)
            redacted_out, dlp_cnt = OutboundDLPFilter.redact_value(raw_out)
            ref_id = redacted_out.get("ref_id") if isinstance(redacted_out, dict) and redacted_out.get("spilled") else None
            ctx.cache.put_tool_result(
                cache_key=cache_key,
                tool_name=spec.name,
                args_hash=ahash,
                policy=spec.cache_policy,
                epoch_digest=epoch_digest,
                result=redacted_out,
                ref_id=ref_id,
                ttl_seconds=spec.ttl_seconds,
                swr_seconds=spec.swr_seconds,
            )
            return redacted_out, dlp_cnt, ref_id

        try:
            (data, dlp_cnt, ref_id), shared = self.sf.do(cache_key, _compute)
        except ToolExecutionError as exc:
            self._audit(ctx, spec, args_redacted, "miss", False, 0, epoch_digest, t0, "error", exc.message)
            raise
        except Exception as exc:
            self._audit(ctx, spec, args_redacted, "miss", False, 0, epoch_digest, t0, "error", str(exc))
            raise ToolExecutionError("tool_failed", f"工具 {spec.name} 执行失败：{exc}") from exc

        ctx.cache.record_metric("L3_TOOL", hit=shared, miss=not shared)
        outcome = "l3_hit" if shared else "miss"
        spilled = bool(isinstance(data, dict) and data.get("spilled"))
        latency_ms = int((time.perf_counter() - t0) * 1000)
        self._audit(ctx, spec, args_redacted, outcome, spilled, dlp_cnt, epoch_digest, t0, "ok", "")
        return ToolExecutionResult(
            tool_name=spec.name,
            tier=spec.tier,
            privacy_level=spec.privacy_level,
            data=data,
            cache_outcome=outcome,
            spilled=spilled,
            ref_id=ref_id,
            dlp_redactions=dlp_cnt,
            epoch_digest=epoch_digest,
            latency_ms=latency_ms,
        )

    def _spawn_swr_refresh(
        self,
        spec: ToolSpec,
        args: dict[str, Any],
        ctx: ToolContext,
        cache_key: str,
        ahash: str,
        epoch_digest: str,
    ) -> None:
        def _bg() -> None:
            try:
                def _refresh() -> None:
                    raw_out = spec.handler(ctx, args)
                    redacted_out, _ = OutboundDLPFilter.redact_value(raw_out)
                    ref_id = redacted_out.get("ref_id") if isinstance(redacted_out, dict) and redacted_out.get("spilled") else None
                    ctx.cache.put_tool_result(
                        cache_key=cache_key,
                        tool_name=spec.name,
                        args_hash=ahash,
                        policy=spec.cache_policy,
                        epoch_digest=epoch_digest,
                        result=redacted_out,
                        ref_id=ref_id,
                        ttl_seconds=spec.ttl_seconds,
                        swr_seconds=spec.swr_seconds,
                    )

                self.sf.do(f"swr:{cache_key}", _refresh)
            except Exception:
                pass

        try:
            self._swr_executor.submit(_bg)
        except RuntimeError:
            pass

    @staticmethod
    def _audit(
        ctx: ToolContext,
        spec: ToolSpec,
        args_redacted: dict[str, Any],
        cache_outcome: str,
        spilled: bool,
        dlp_redactions: int,
        epoch_digest: str,
        t0: float,
        status: str,
        error: str,
    ) -> None:
        try:
            ctx.agent_store.record_audit(
                session_id=ctx.session_id,
                channel=ctx.channel,
                tool_name=spec.name,
                tier=spec.tier,
                privacy_level=spec.privacy_level,
                args_redacted=args_redacted,
                cache_outcome=cache_outcome,
                spilled=spilled,
                dlp_redactions=dlp_redactions,
                epoch_digest=epoch_digest,
                latency_ms=int((time.perf_counter() - t0) * 1000),
                status=status,
                error=error,
            )
        except Exception:
            pass
