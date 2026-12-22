# -*- coding: utf-8 -*-
"""运行配置：数据根目录（真实或演示）、状态库、前端产物目录。"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

def repo_root_of(api_root: Path) -> Path:
    """apps/api 的上两级是仓库根；镜像里代码直接放在 /app，上面没有仓库根，只能退回自身（由 LIFEHUB_DATA_ROOT 指定数据）。"""
    return api_root.parents[1] if len(api_root.parents) > 1 else api_root


API_ROOT = Path(__file__).resolve().parents[1]   # apps/api；镜像里是 /app
REPO_ROOT = repo_root_of(API_ROOT)               # 仓库根，真实数据（事实/ 与各事项）就在这里
DEMO_ROOT = API_ROOT / "demo"


@dataclass(frozen=True)
class Settings:
    data_root: Path
    demo: bool
    state_db: Path | None      # None = 内存库，重启即清空
    web_dist: Path | None      # 前端构建产物；目录不存在就只提供接口
    ledger_db: Path | None = None  # 真实模式下的本地账本库（配置 LIFEHUB_LEDGER_DB 时启用）
    fixed_today: date | None = None  # 可选：固定当前日期（契约导出与确定性回归测试使用）
    api_token: str | None = None     # 可选：非回环请求或自动化脚本鉴权令牌（LIFEHUB_API_TOKEN）
    require_auth: bool = False       # 设为 True 时强制全部 /api/* 鉴权（含回环反代流量）
    auth_username: str = "admin"     # 单用户登录名（LIFEHUB_AUTH_USER）
    auth_password_hash: str | None = None  # scrypt 密码哈希（LIFEHUB_AUTH_PASSWORD_HASH）
    cookie_secure: bool = False      # 生产 HTTPS 下设为 True（LIFEHUB_COOKIE_SECURE=1）
    session_days: int = 30           # 会话 Cookie 有效期（天）
    disable_docs: bool = False       # 生产公网关闭 /api/docs 与 openapi.json
    trust_proxy_headers: bool = False  # 仅在受信本机反代后启用，取 X-Real-IP 做限流
    deepseek_api_key: str | None = None          # DeepSeek API 密钥（LIFEHUB_DEEPSEEK_API_KEY）
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model_routine: str = "deepseek-flash"
    deepseek_model_monthly: str = "deepseek-flash"
    deepseek_web_tools: bool = True              # 是否声明官方 deepseek_web_search / deepseek_read_url 工具
    radar_webhook_url: str | None = None         # 可选：高优情报 Webhook 推送地址（飞书/企微/Bark/Server酱）
    radar_scheduler_enabled: bool = True         # 真实模式下是否启动内置定时调度器（LIFEHUB_RADAR_SCHEDULER=0 可关闭）
    mail_imap_host: str | None = None            # 专用记账邮箱 IMAP 地址（LIFEHUB_MAIL_IMAP_HOST）
    mail_imap_port: int = 993                    # IMAP SSL 端口（LIFEHUB_MAIL_IMAP_PORT）
    mail_imap_user: str | None = None            # 专用记账邮箱账号（LIFEHUB_MAIL_USER）
    mail_imap_password: str | None = None        # IMAP 授权码，绝不进 git（LIFEHUB_MAIL_PASSWORD）
    mail_imap_folder: str = "INBOX"              # 监听目录（LIFEHUB_MAIL_FOLDER）
    reports_dir_override: Path | None = None     # 运行期上传归档报表目录（LIFEHUB_REPORTS_DIR），不污染只读 git 仓库
    statement_dir: Path | None = None            # 原始 .eml 账单留档目录（LIFEHUB_STATEMENT_DIR）
    statement_sync_scheduler_enabled: bool = True  # 是否启用银行账单定时同步（LIFEHUB_STATEMENT_SYNC_SCHEDULER）
    statement_sync_hours: str = "09:00,21:00"    # 每日巡检时刻（Asia/Shanghai，逗号分隔）
    statement_ai_classify: bool = False          # 可选：未命中规则时是否调用 DeepSeek 生成分类建议
    statement_webhook_url: str | None = None     # 可选：账单提醒专用 Webhook（留空则复用 LIFEHUB_RADAR_WEBHOOK_URL）
    vault_master_key: str | None = None          # 全渠道账单密码簿主密钥（LIFEHUB_VAULT_MASTER_KEY）
    vision_api_key: str | None = None            # 账单密码截图识别 VLM 密钥（LIFEHUB_VISION_API_KEY）
    vision_base_url: str | None = None           # 账单密码截图识别 OpenAI 兼容基址（LIFEHUB_VISION_BASE_URL）
    vision_model: str | None = None              # 账单密码截图识别视觉模型名（LIFEHUB_VISION_MODEL）
    agent_db: Path | None = None                 # Agent 运行库路径（LIFEHUB_AGENT_DB；demo 为 None=内存库）
    cache_db: Path | None = None                 # 可重建缓存库路径（LIFEHUB_CACHE_DB；绝不进备份）
    vault_dir: Path | None = None                # 轻量文档原件库路径（LIFEHUB_VAULT_DIR；纳入备份）
    mcp_http_enabled: bool = False               # 是否启用远程 Streamable HTTP /mcp 端点（LIFEHUB_MCP_HTTP_ENABLED）
    mcp_token: str | None = None                 # /mcp 独立 Bearer 鉴权令牌（LIFEHUB_MCP_TOKEN）
    mcp_readonly: bool = False                   # MCP 通道是否强制只读（LIFEHUB_MCP_READONLY）
    agent_api_key: str | None = None             # Agent 主力模型密钥（默认回退 LIFEHUB_DEEPSEEK_API_KEY）
    agent_base_url: str | None = None            # Agent 模型 OpenAI 兼容基址（默认回退 LIFEHUB_DEEPSEEK_BASE_URL）
    agent_model_chat: str = "deepseek-chat"      # Agent 对话主力模型（LIFEHUB_AGENT_MODEL_CHAT）
    agent_model_compaction: str = "deepseek-chat"  # 会话增量压缩模型（LIFEHUB_AGENT_MODEL_COMPACTION）
    agent_local_base_url: str | None = None      # 预留：本地 P0 隐私模型基址（LIFEHUB_AGENT_LOCAL_BASE_URL）
    agent_local_model: str | None = None         # 预留：本地 P0 隐私模型名（LIFEHUB_AGENT_LOCAL_MODEL）
    agent_daily_budget_cny: float = 5.0          # Agent 每日费用熔断阈值（人民币）
    agent_monthly_budget_cny: float = 80.0       # Agent 每月费用熔断阈值（人民币）
    agent_max_steps: int = 8                     # 单轮对话最大工具调用步数上限
    proactive_scheduler_enabled: bool = True     # 是否启用主动巡检与周报定时调度（LIFEHUB_PROACTIVE_SCHEDULER）
    proactive_webhook_url: str | None = None     # 可选：主动巡检与周报推送 Webhook（留空复用 radar_webhook_url）
    feishu_enabled: bool = False                 # 是否启用飞书机器人 Webhook 通道（LIFEHUB_FEISHU_ENABLED）
    feishu_app_id: str | None = None             # 飞书应用 App ID（LIFEHUB_FEISHU_APP_ID）
    feishu_app_secret: str | None = None         # 飞书应用 App Secret（LIFEHUB_FEISHU_APP_SECRET）
    feishu_verification_token: str | None = None # 飞书事件订阅 Verification Token（LIFEHUB_FEISHU_VERIFICATION_TOKEN）
    feishu_encrypt_key: str | None = None        # 可选：飞书回调签名校验密钥（LIFEHUB_FEISHU_ENCRYPT_KEY）
    feishu_allowed_open_ids: tuple[str, ...] = ()  # 飞书私信允许访问的 open_id 白名单（逗号分隔）

    @property
    def reports_dir(self) -> Path:
        return self.data_root / "收支" / "报表"

    @property
    def upload_reports_dir(self) -> Path:
        """网页端上传新归档报表的落盘目录；配置 LIFEHUB_REPORTS_DIR 时与只读 git 仓库彻底解耦。"""
        if self.reports_dir_override is not None:
            return self.reports_dir_override
        return self.reports_dir

    @property
    def default_ledger_db(self) -> Path:
        if self.ledger_db is not None:
            return self.ledger_db
        if self.state_db is not None:
            return self.state_db.parent / "ledger.db"
        return self.data_root / ".lifehub" / "ledger.db"

    @property
    def effective_statement_dir(self) -> Path:
        if self.statement_dir is not None:
            return self.statement_dir
        return self.default_ledger_db.parent / "statements"

    @property
    def mail_configured(self) -> bool:
        return bool(self.mail_imap_host and self.mail_imap_user and self.mail_imap_password)

    @property
    def effective_vision_api_key(self) -> str | None:
        return self.vision_api_key or self.agent_api_key or self.deepseek_api_key

    @property
    def vision_configured(self) -> bool:
        return bool(self.effective_vision_api_key and self.vision_base_url and self.vision_model)

    @property
    def effective_vault_key_file(self) -> Path | None:
        if self.demo:
            return None
        return self.default_ledger_db.parent / ".vault.key"

    @property
    def effective_agent_db(self) -> Path | None:
        if self.agent_db is not None:
            return self.agent_db
        if self.demo:
            return None
        if self.state_db is not None:
            return self.state_db.parent / "agent.db"
        return self.data_root / ".lifehub" / "agent.db"

    @property
    def effective_cache_db(self) -> Path | None:
        if self.cache_db is not None:
            return self.cache_db
        if self.demo:
            return None
        if self.state_db is not None:
            return self.state_db.parent / "cache.db"
        return self.data_root / ".lifehub" / "cache.db"

    @property
    def effective_vault_dir(self) -> Path | None:
        if self.vault_dir is not None:
            return self.vault_dir
        if self.demo:
            return None
        if self.state_db is not None:
            return self.state_db.parent / "vault"
        return self.data_root / ".lifehub" / "vault"

    @property
    def effective_agent_api_key(self) -> str | None:
        return self.agent_api_key or self.deepseek_api_key

    @property
    def effective_agent_base_url(self) -> str:
        return (self.agent_base_url or self.deepseek_base_url).rstrip("/")

    @property
    def agent_configured(self) -> bool:
        return bool(self.effective_agent_api_key)

    @property
    def effective_proactive_webhook_url(self) -> str | None:
        return self.proactive_webhook_url or self.radar_webhook_url

    @property
    def feishu_configured(self) -> bool:
        return bool(self.feishu_enabled and self.feishu_verification_token)


def _env_bool(name: str, *, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, *, default: int, minimum: int = 1) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return max(minimum, int(raw.strip()))
    except ValueError:
        return default


def _env_float(name: str, *, default: float, minimum: float = 0.0) -> float:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return max(minimum, float(raw.strip()))
    except ValueError:
        return default


def load_settings(*, demo_override: bool | None = None) -> Settings:
    """不带任何环境变量启动时读演示数据，绝不碰真实数据。

    环境变量：
      LIFEHUB_DATA=demo|real           数据模式，默认 demo
      LIFEHUB_DATA_ROOT=路径           real 模式下的数据根目录，默认仓库根
      LIFEHUB_STATE_DB=路径            状态库文件；不给则 demo 用内存库、real 用数据根下 .lifehub/state.db
      LIFEHUB_LEDGER_DB=路径           real 模式下的收支 SQLite 库路径；未设置时记账接口返回 501
      LIFEHUB_WEB_DIST=路径            前端构建产物目录
      LIFEHUB_API_TOKEN=令牌           可选：Bearer / X-API-Token 令牌
      LIFEHUB_REQUIRE_AUTH=1           强制全部 /api/* 鉴权（反代部署必开，不再豁免回环地址）
      LIFEHUB_AUTH_USER=用户名         登录用户名，默认 admin
      LIFEHUB_AUTH_PASSWORD_HASH=哈希  scrypt 密码哈希（由 python -m lifehub hash-password 生成）
      LIFEHUB_COOKIE_SECURE=1          HTTPS 环境下给会话 Cookie 加 Secure 属性
      LIFEHUB_SESSION_DAYS=30          登录态有效天数，默认 30
      LIFEHUB_DISABLE_DOCS=1           关闭 /api/docs 与 openapi.json（开启强制鉴权时默认关闭）
      LIFEHUB_TRUST_PROXY=1            信任本机反代传入的 X-Real-IP（用于登录限流）
    """
    demo = (os.environ.get("LIFEHUB_DATA", "demo") != "real") if demo_override is None else bool(demo_override)
    root = DEMO_ROOT if demo else Path(os.environ.get("LIFEHUB_DATA_ROOT") or REPO_ROOT)
    db = os.environ.get("LIFEHUB_STATE_DB")
    state_db = Path(db) if db else (None if demo else root / ".lifehub" / "state.db")
    ldb = os.environ.get("LIFEHUB_LEDGER_DB")
    ledger_db = Path(ldb) if (ldb and not demo) else None
    dist = Path(os.environ.get("LIFEHUB_WEB_DIST") or REPO_ROOT / "apps" / "web" / "dist")
    token = (os.environ.get("LIFEHUB_API_TOKEN") or "").strip() or None
    require_auth = _env_bool("LIFEHUB_REQUIRE_AUTH", default=False)
    auth_username = (os.environ.get("LIFEHUB_AUTH_USER") or "admin").strip() or "admin"
    auth_password_hash = (os.environ.get("LIFEHUB_AUTH_PASSWORD_HASH") or "").strip() or None
    cookie_secure = _env_bool("LIFEHUB_COOKIE_SECURE", default=False)
    session_days = _env_int("LIFEHUB_SESSION_DAYS", default=30, minimum=1)
    disable_docs = _env_bool("LIFEHUB_DISABLE_DOCS", default=require_auth)
    trust_proxy = _env_bool("LIFEHUB_TRUST_PROXY", default=False)
    deepseek_api_key = (os.environ.get("LIFEHUB_DEEPSEEK_API_KEY") or "").strip() or None
    deepseek_base_url = (os.environ.get("LIFEHUB_DEEPSEEK_BASE_URL") or "https://api.deepseek.com").strip().rstrip("/")
    deepseek_model_routine = (os.environ.get("LIFEHUB_DEEPSEEK_MODEL_ROUTINE") or "deepseek-flash").strip() or "deepseek-flash"
    deepseek_model_monthly = (os.environ.get("LIFEHUB_DEEPSEEK_MODEL_MONTHLY") or "deepseek-flash").strip() or "deepseek-flash"
    deepseek_web_tools = _env_bool("LIFEHUB_DEEPSEEK_WEB_TOOLS", default=True)
    radar_webhook_url = (os.environ.get("LIFEHUB_RADAR_WEBHOOK_URL") or "").strip() or None
    radar_scheduler_enabled = _env_bool("LIFEHUB_RADAR_SCHEDULER", default=not demo)
    mail_imap_host = (os.environ.get("LIFEHUB_MAIL_IMAP_HOST") or "").strip() or None
    mail_imap_port = _env_int("LIFEHUB_MAIL_IMAP_PORT", default=993, minimum=1)
    mail_imap_user = (os.environ.get("LIFEHUB_MAIL_USER") or "").strip() or None
    mail_imap_password = (os.environ.get("LIFEHUB_MAIL_PASSWORD") or "").strip() or None
    mail_imap_folder = (os.environ.get("LIFEHUB_MAIL_FOLDER") or "INBOX").strip() or "INBOX"
    rdir = (os.environ.get("LIFEHUB_REPORTS_DIR") or "").strip()
    reports_dir_override = Path(rdir) if rdir else None
    sdir = (os.environ.get("LIFEHUB_STATEMENT_DIR") or "").strip()
    statement_dir = Path(sdir) if sdir else None
    statement_sync_scheduler_enabled = _env_bool("LIFEHUB_STATEMENT_SYNC_SCHEDULER", default=not demo)
    statement_sync_hours = (os.environ.get("LIFEHUB_STATEMENT_SYNC_HOURS") or "09:00,21:00").strip() or "09:00,21:00"
    statement_ai_classify = _env_bool("LIFEHUB_STATEMENT_AI_CLASSIFY", default=False)
    statement_webhook_url = (os.environ.get("LIFEHUB_STATEMENT_WEBHOOK_URL") or "").strip() or None
    vault_master_key = (os.environ.get("LIFEHUB_VAULT_MASTER_KEY") or "").strip() or None
    vision_api_key = (os.environ.get("LIFEHUB_VISION_API_KEY") or "").strip() or None
    vision_base_url = (os.environ.get("LIFEHUB_VISION_BASE_URL") or "").strip().rstrip("/") or None
    vision_model = (os.environ.get("LIFEHUB_VISION_MODEL") or "").strip() or None
    adb = (os.environ.get("LIFEHUB_AGENT_DB") or "").strip()
    agent_db = Path(adb) if (adb and not demo) else None
    cdb = (os.environ.get("LIFEHUB_CACHE_DB") or "").strip()
    cache_db = Path(cdb) if (cdb and not demo) else None
    vdir = (os.environ.get("LIFEHUB_VAULT_DIR") or "").strip()
    vault_dir = Path(vdir) if (vdir and not demo) else None
    mcp_http_enabled = _env_bool("LIFEHUB_MCP_HTTP_ENABLED", default=False)
    mcp_token = (os.environ.get("LIFEHUB_MCP_TOKEN") or "").strip() or None
    mcp_readonly = _env_bool("LIFEHUB_MCP_READONLY", default=False)
    agent_api_key = (os.environ.get("LIFEHUB_AGENT_API_KEY") or "").strip() or None
    agent_base_url = (os.environ.get("LIFEHUB_AGENT_BASE_URL") or "").strip().rstrip("/") or None
    agent_model_chat = (os.environ.get("LIFEHUB_AGENT_MODEL_CHAT") or "deepseek-chat").strip() or "deepseek-chat"
    agent_model_compaction = (
        (os.environ.get("LIFEHUB_AGENT_MODEL_COMPACTION") or agent_model_chat).strip() or agent_model_chat
    )
    agent_local_base_url = (os.environ.get("LIFEHUB_AGENT_LOCAL_BASE_URL") or "").strip().rstrip("/") or None
    agent_local_model = (os.environ.get("LIFEHUB_AGENT_LOCAL_MODEL") or "").strip() or None
    agent_daily_budget_cny = _env_float("LIFEHUB_AGENT_DAILY_BUDGET_CNY", default=5.0, minimum=0.0)
    agent_monthly_budget_cny = _env_float("LIFEHUB_AGENT_MONTHLY_BUDGET_CNY", default=80.0, minimum=0.0)
    agent_max_steps = _env_int("LIFEHUB_AGENT_MAX_STEPS", default=8, minimum=1)
    proactive_scheduler_enabled = _env_bool("LIFEHUB_PROACTIVE_SCHEDULER", default=not demo)
    proactive_webhook_url = (os.environ.get("LIFEHUB_PROACTIVE_WEBHOOK_URL") or "").strip() or None
    feishu_enabled = _env_bool("LIFEHUB_FEISHU_ENABLED", default=False)
    feishu_app_id = (os.environ.get("LIFEHUB_FEISHU_APP_ID") or "").strip() or None
    feishu_app_secret = (os.environ.get("LIFEHUB_FEISHU_APP_SECRET") or "").strip() or None
    feishu_verification_token = (os.environ.get("LIFEHUB_FEISHU_VERIFICATION_TOKEN") or "").strip() or None
    feishu_encrypt_key = (os.environ.get("LIFEHUB_FEISHU_ENCRYPT_KEY") or "").strip() or None
    raw_open_ids = (os.environ.get("LIFEHUB_FEISHU_ALLOWED_OPEN_IDS") or "").strip()
    feishu_allowed_open_ids = tuple(x.strip() for x in raw_open_ids.split(",") if x.strip())
    return Settings(
        data_root=root,
        demo=demo,
        state_db=state_db,
        web_dist=dist,
        ledger_db=ledger_db,
        api_token=token,
        require_auth=require_auth,
        auth_username=auth_username,
        auth_password_hash=auth_password_hash,
        cookie_secure=cookie_secure,
        session_days=session_days,
        disable_docs=disable_docs,
        trust_proxy_headers=trust_proxy,
        deepseek_api_key=deepseek_api_key,
        deepseek_base_url=deepseek_base_url,
        deepseek_model_routine=deepseek_model_routine,
        deepseek_model_monthly=deepseek_model_monthly,
        deepseek_web_tools=deepseek_web_tools,
        radar_webhook_url=radar_webhook_url,
        radar_scheduler_enabled=radar_scheduler_enabled,
        mail_imap_host=mail_imap_host,
        mail_imap_port=mail_imap_port,
        mail_imap_user=mail_imap_user,
        mail_imap_password=mail_imap_password,
        mail_imap_folder=mail_imap_folder,
        reports_dir_override=reports_dir_override,
        statement_dir=statement_dir,
        statement_sync_scheduler_enabled=statement_sync_scheduler_enabled,
        statement_sync_hours=statement_sync_hours,
        statement_ai_classify=statement_ai_classify,
        statement_webhook_url=statement_webhook_url,
        vault_master_key=vault_master_key,
        vision_api_key=vision_api_key,
        vision_base_url=vision_base_url,
        vision_model=vision_model,
        agent_db=agent_db,
        cache_db=cache_db,
        vault_dir=vault_dir,
        mcp_http_enabled=mcp_http_enabled,
        mcp_token=mcp_token,
        mcp_readonly=mcp_readonly,
        agent_api_key=agent_api_key,
        agent_base_url=agent_base_url,
        agent_model_chat=agent_model_chat,
        agent_model_compaction=agent_model_compaction,
        agent_local_base_url=agent_local_base_url,
        agent_local_model=agent_local_model,
        agent_daily_budget_cny=agent_daily_budget_cny,
        agent_monthly_budget_cny=agent_monthly_budget_cny,
        agent_max_steps=agent_max_steps,
        proactive_scheduler_enabled=proactive_scheduler_enabled,
        proactive_webhook_url=proactive_webhook_url,
        feishu_enabled=feishu_enabled,
        feishu_app_id=feishu_app_id,
        feishu_app_secret=feishu_app_secret,
        feishu_verification_token=feishu_verification_token,
        feishu_encrypt_key=feishu_encrypt_key,
        feishu_allowed_open_ids=feishu_allowed_open_ids,
    )
