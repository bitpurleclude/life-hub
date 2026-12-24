# -*- coding: utf-8 -*-
"""应用装配：路由、统一错误格式、前端静态产物托管。"""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date
import logging
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from lifehub import __version__
from lifehub.agent import AgentRuntime, AgentStore, ModelRouter
from lifehub.agent.db import seed_demo_agent
from lifehub.api.common import ApiError
from lifehub.api.ledger_manager import LedgerManager
from lifehub.api.routes import agent as agent_routes
from lifehub.api.routes import auth, car, car_garage, car_radar, house, house_renovation, im, ledger, overview, system, trips
from lifehub.api.routes.auth import LOOPBACK_HOSTS, authenticate_request
from lifehub.auth import LoginRateLimiter
from lifehub.backup import backup_real_databases
from lifehub.bill_pipeline import BillPipeline
from lifehub.cache import CacheStore, EpochBus, Singleflight, SnapshotManager, SpilloverManager
from lifehub.edge import EdgeManager
from lifehub.evolution import EvolutionEngine
from lifehub.im import FeishuAdapter
from lifehub.infra.http import close_http_client
from lifehub.ledger import connect
from lifehub.ledger_demo import seed_demo
from lifehub.mcp import MCPServer, create_mcp_http_router
from lifehub.proactive import ProactiveEngine, ProactiveScheduler
from lifehub.vault import VaultManager
from lifehub.radar import CarRadarRunner, CarRadarScheduler
from lifehub.radar_demo import seed_demo_radar
from lifehub.settings import Settings, load_settings
from lifehub.sources import get_world
from lifehub.state import StateStore
from lifehub.statement_demo import seed_demo_statements
from lifehub.statement_sync import StatementSyncRunner, StatementSyncScheduler
from lifehub.tools import ToolContext, ToolGateway, build_default_registry

API_PREFIX = "/api/v1"
PUBLIC_API_PATHS = {
    f"{API_PREFIX}/auth/status",
    f"{API_PREFIX}/auth/login",
    f"{API_PREFIX}/auth/logout",
    f"{API_PREFIX}/im/feishu/webhook",
    f"{API_PREFIX}/im/feishu/card-action",
}
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
logger = logging.getLogger("lifehub.api")


def _error(status: int, code: str, message: str, request: Request, details=None, *, rid: str | None = None) -> JSONResponse:
    req_id = rid or request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    return JSONResponse(status_code=status,
                        content={"error": {"code": code, "message": message, "requestId": req_id, "details": details}})


def _origin_matches_host(origin_or_referer: str, host_header: str) -> bool:
    if not host_header:
        return True
    parsed = urlsplit(origin_or_referer)
    if not parsed.netloc:
        return False
    return parsed.netloc.lower() == host_header.strip().lower()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def _lifespan(app_inst: FastAPI):
        sched = getattr(app_inst.state, "radar_scheduler", None)
        stmt_sched = getattr(app_inst.state, "statement_scheduler", None)
        pro_sched = getattr(app_inst.state, "proactive_scheduler", None)
        if sched is not None:
            sched.start()
        if stmt_sched is not None:
            stmt_sched.start()
        if pro_sched is not None:
            pro_sched.start()
        try:
            yield
        finally:
            for name, obj, method in (
                ("proactive_scheduler", pro_sched, "stop"),
                ("statement_scheduler", stmt_sched, "stop"),
                ("radar_scheduler", sched, "stop"),
                ("agent_runtime", getattr(app_inst.state, "agent_runtime", None), "shutdown"),
                ("radar_runner", getattr(app_inst.state, "radar_runner", None), "shutdown"),
                ("feishu_adapter", getattr(app_inst.state, "feishu_adapter", None), "shutdown"),
                ("tool_gateway", getattr(app_inst.state, "tool_gateway", None), "shutdown"),
            ):
                if obj is not None:
                    try:
                        getattr(obj, method)()
                    except Exception:
                        logger.warning("关闭组件 %s 失败", name, exc_info=True)
            try:
                close_http_client()
            except Exception:
                logger.warning("关闭共享 HTTP 客户端失败", exc_info=True)
            for name, obj in (
                ("ledger", getattr(app_inst.state, "ledger", None)),
                ("cache_store", getattr(app_inst.state, "cache_store", None)),
                ("agent_store", getattr(app_inst.state, "agent_store", None)),
                ("state", getattr(app_inst.state, "state", None)),
            ):
                if obj is not None:
                    try:
                        obj.close()
                    except Exception:
                        logger.warning("关闭存储 %s 失败", name, exc_info=True)

    app = FastAPI(
        title="life-hub API",
        version=__version__,
        summary="个人事务系统的数据接口：事项、待办、买车、买房、车房联动、收支",
        openapi_url=None if settings.disable_docs else f"{API_PREFIX}/openapi.json",
        docs_url=None if settings.disable_docs else "/api/docs",
        redoc_url=None,
        lifespan=_lifespan,
    )
    app.state.settings = settings
    app.state.login_limiter = LoginRateLimiter()
    if not settings.demo:
        backup_real_databases(
            settings.state_db,
            settings.ledger_db,
            settings.effective_agent_db,
            vault_dir=settings.effective_vault_dir,
        )
    fixed_now = f"{settings.fixed_today.isoformat()}T00:00:00" if settings.fixed_today is not None else None
    app.state.state = StateStore(settings.state_db, fixed_now=fixed_now)
    if settings.demo:
        seed_demo_radar(app.state.state, fixed_today=settings.fixed_today)
    app.state.ledger_manager = None
    if settings.demo:
        app.state.ledger = seed_demo(connect())
        seed_demo_statements(app.state.ledger)
    elif settings.ledger_db is not None:
        mgr = LedgerManager(
            settings.ledger_db,
            settings.reports_dir,
            upload_dir=settings.upload_reports_dir,
        )
        app.state.ledger_manager = mgr
        app.state.ledger = mgr.get()
    else:
        app.state.ledger = None

    def _current_ledger():
        mgr_local = app.state.ledger_manager
        if mgr_local is not None:
            led_local = mgr_local.get()
            app.state.ledger = led_local
            return led_local
        return app.state.ledger

    # M1/M2/M3：缓存总线、统一工具网关、MCP Server 与 Agent 运行时
    app.state.cache_store = CacheStore(settings.effective_cache_db)
    app.state.epoch_bus = EpochBus(
        store=app.state.state,
        data_root=settings.data_root,
        ledger_provider=_current_ledger,
    )

    def _bump_ledger_epoch() -> None:
        app.state.epoch_bus.bump("ledger")

    if app.state.ledger_manager is not None:
        app.state.ledger_manager.set_on_ledger_change(_bump_ledger_epoch)
    elif app.state.ledger is not None:
        app.state.ledger.set_on_write_callback(_bump_ledger_epoch)

    sf = Singleflight()
    app.state.snapshots = SnapshotManager(
        cache=app.state.cache_store,
        epoch_bus=app.state.epoch_bus,
        singleflight=sf,
    )
    app.state.spillover = SpilloverManager(app.state.cache_store)
    app.state.agent_store = AgentStore(settings.effective_agent_db)
    app.state.radar_runner = CarRadarRunner(
        settings=settings,
        store=app.state.state,
        agent_store=app.state.agent_store,
    )
    app.state.radar_scheduler = CarRadarScheduler(
        settings=settings,
        store=app.state.state,
        runner=app.state.radar_runner,
    )
    app.state.bill_pipeline = BillPipeline(
        settings=settings,
        ledger_provider=_current_ledger,
        ledger_manager_provider=lambda: app.state.ledger_manager,
    )
    app.state.statement_runner = StatementSyncRunner(
        settings=settings,
        ledger_provider=_current_ledger,
        agent_store=app.state.agent_store,
        epoch_bus=app.state.epoch_bus,
    )
    app.state.statement_scheduler = StatementSyncScheduler(
        settings=settings,
        runner=app.state.bill_pipeline,
    )
    app.state.vault_manager = VaultManager(
        vault_dir=settings.effective_vault_dir,
        agent_store=app.state.agent_store,
        cache_store=app.state.cache_store,
        epoch_bus=app.state.epoch_bus,
    )
    app.state.evolution_engine = EvolutionEngine(
        agent_store=app.state.agent_store,
        epoch_bus=app.state.epoch_bus,
    )
    app.state.edge_manager = EdgeManager(
        agent_store=app.state.agent_store,
        cache_store=app.state.cache_store,
        settings=settings,
    )
    if settings.demo:
        seed_demo_agent(app.state.agent_store, fixed_today=settings.fixed_today)
        app.state.vault_manager.seed_demo_vault(fixed_today=settings.fixed_today)
        app.state.evolution_engine.seed_demo_evolution(fixed_today=settings.fixed_today)
    app.state.tool_registry = build_default_registry()
    app.state.state.sync_epoch_fingerprint("tool_schema", app.state.tool_registry.schema_hash())
    app.state.tool_gateway = ToolGateway(app.state.tool_registry, singleflight=sf)
    app.state.model_router = ModelRouter(settings=settings, agent_store=app.state.agent_store)
    app.state.agent_runtime = AgentRuntime(
        gateway=app.state.tool_gateway,
        agent_store=app.state.agent_store,
        router=app.state.model_router,
    )

    def make_tool_context(channel: str, *, readonly_mode: bool = False) -> ToolContext:
        return ToolContext(
            world_provider=lambda: get_world(settings.data_root, settings.demo),
            state=app.state.state,
            ledger_provider=_current_ledger,
            settings=settings,
            today_provider=lambda: settings.fixed_today or date.today(),
            epoch_bus=app.state.epoch_bus,
            cache=app.state.cache_store,
            snapshots=app.state.snapshots,
            spillover=app.state.spillover,
            agent_store=app.state.agent_store,
            vault_manager=app.state.vault_manager,
            evolution_engine=app.state.evolution_engine,
            channel=channel,
            readonly_mode=readonly_mode,
        )

    app.state.tool_context_factory = make_tool_context

    app.state.mcp_server = MCPServer(
        gateway=app.state.tool_gateway,
        context_factory=lambda channel: make_tool_context(channel, readonly_mode=settings.mcp_readonly),
    )
    app.state.proactive_engine = ProactiveEngine(
        settings=settings,
        state=app.state.state,
        agent_store=app.state.agent_store,
        world_provider=lambda: get_world(settings.data_root, settings.demo),
        ledger_provider=_current_ledger,
        today_provider=lambda: settings.fixed_today or date.today(),
        epoch_bus=app.state.epoch_bus,
    )
    app.state.proactive_scheduler = ProactiveScheduler(
        settings=settings,
        engine=app.state.proactive_engine,
    )
    app.state.feishu_adapter = FeishuAdapter(
        settings=settings,
        agent_store=app.state.agent_store,
        cache_store=app.state.cache_store,
        epoch_bus=app.state.epoch_bus,
        runtime=app.state.agent_runtime,
        context_factory=lambda channel: make_tool_context(channel, readonly_mode=False),
    )

    @app.middleware("http")
    async def _auth_and_csrf(request: Request, call_next):
        client_host = (request.client.host if request.client else "") or ""
        is_loopback = client_host in LOOPBACK_HOSTS
        path = request.url.path

        # 1. 鉴权：开启 LIFEHUB_REQUIRE_AUTH=1 时（公网/反代部署）不再豁免回环地址；
        #    否则仅对非本机回环访问强制鉴权（兼容本机开发与局域网模式）。
        need_auth = (
            path.startswith("/api/")
            and path not in PUBLIC_API_PATHS
            and (settings.require_auth or not is_loopback)
            and not (not settings.require_auth and not settings.disable_docs and path == "/api/docs")
        )
        if need_auth:
            if not settings.api_token and not settings.auth_password_hash:
                return _error(
                    401,
                    "unauthorized",
                    "服务端未配置鉴权凭据（请配置 LIFEHUB_AUTH_PASSWORD_HASH 或 LIFEHUB_API_TOKEN）",
                    request,
                )
            user = await run_in_threadpool(authenticate_request, request, settings, app.state.state)
            if user is None:
                return _error(401, "unauthorized", "请先登录或提供有效的 API 令牌", request)

        # 2. 写请求防跨站 CSRF：若带 Origin 或 Referer，其 host 必须与请求 Host 一致
        if request.method.upper() in WRITE_METHODS:
            host = request.headers.get("host") or ""
            origin = request.headers.get("origin")
            referer = request.headers.get("referer")
            if origin and not _origin_matches_host(origin, host):
                return _error(403, "forbidden_origin", "拒绝跨站写请求（Origin 不匹配）", request)
            if not origin and referer and not _origin_matches_host(referer, host):
                return _error(403, "forbidden_origin", "拒绝跨站写请求（Referer 不匹配）", request)

        return await call_next(request)

    @app.get("/healthz", include_in_schema=False)
    def healthz():
        return {"status": "ok"}

    for r in (
        auth.router,
        system.router,
        overview.router,
        car.router,
        car_radar.router,
        car_garage.router,
        car.plan_router,
        house.router,
        house_renovation.router,
        ledger.router,
        trips.router,
        agent_routes.router,
        im.router,
    ):
        app.include_router(r, prefix=API_PREFIX)
    app.include_router(create_mcp_http_router())

    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):
        return _error(exc.status, exc.code, exc.message, request, exc.details)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        details = [{"field": ".".join(str(x) for x in e["loc"]), "message": e["msg"]} for e in exc.errors()]
        return _error(422, "validation_failed", "参数校验失败", request, details)

    dist = Path(settings.web_dist) if settings.web_dist else None
    web_index = dist / "index.html" if dist and (dist / "index.html").is_file() else None

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        # 前端是单页应用：非 /api 的 404 一律回首页，由前端路由接管
        if exc.status_code == 404 and web_index and not request.url.path.startswith("/api"):
            return FileResponse(web_index)
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, f"http_{exc.status_code}")
        return _error(exc.status_code, code, str(exc.detail), request)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        logger.exception("未处理异常 [requestId=%s] %s %s", rid, request.method, request.url.path, exc_info=exc)
        return _error(500, "internal_error", "服务内部错误", request, rid=rid)

    if web_index:
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")
    else:

        @app.get("/", include_in_schema=False)
        def root():
            return {"name": "life-hub API", "version": __version__, "docs": "/api/docs",
                    "dataMode": "demo" if settings.demo else "real"}

    return app
