# life-hub 后端（`apps/api/`）

一个 Python 包 `lifehub`：把 `事实/` 和各事项目录里的 YAML、Markdown 读进来，算清楚，再通过 `/api/v1` 提供接口。公式只写在 `lifehub/core/`。

## 首次准备

```bash
bash apps/api/scripts/setup.sh      # 在仓库根建 .venv 并装依赖（.venv 已忽略，不进 git）
source .venv/bin/activate
cd apps/api
```

## 日常命令（都在本目录下执行）

| 命令 | 作用 |
|---|---|
| `python -m lifehub serve` | 起服务。默认读演示数据，只监听本机 8787，接口文档在 `/api/docs` |
| `LIFEHUB_DATA=real python -m lifehub serve` | 读真实数据仓（可通过 `--data-root` 或 `LIFEHUB_DATA_ROOT` 指定路径） |
| `python -m lifehub check` | 检查闸门，查真实数据；加 `--demo` 查演示数据 |
| `python -m lifehub init-data <目标路径>` | 从演示数据模板初始化一份独立的个人私有数据目录（支持 `--force`） |
| `python -m lifehub import-ledger` | 从 `统一收支报表_*.xlsx` 与 `AI复核包_*.zip` 导入真实账本到本地 `ledger.db` |
| `python -m lifehub sync-statements` | 拉取或解析银行信用卡电子对账单（支持 `--eml`、`--reparse`、`--dry-run`） |
| `python -m lifehub car-radar --mode routine` | 手动执行一次选车情报雷达联网检索（支持 `routine` / `monthly` 与 `--dry-run`） |
| `python -m lifehub mcp` | 启动 MCP Server（默认 `--transport stdio`，支持 `--readonly`、`--demo`、`--data-root`） |
| `python -m lifehub backup --keep 14` | 执行 SQLite 在线备份与轮转（`state.db`、`ledger.db`、`agent.db` 及按需归档 `vault/`） |
| `python -m lifehub hash-password` | 交互式生成 `scrypt` 密码哈希（支持 `--stdin`），写入 `LIFEHUB_AUTH_PASSWORD_HASH` |
| `python -m lifehub generate-vault-key` | 生成 32 字节 AES-256-GCM 账单密码簿主密钥，写入 `LIFEHUB_VAULT_MASTER_KEY` |
| `python -m lifehub export-contract` | 重新导出 `contracts/`（契约、示例响应、mock 索引） |
| `python -m pytest` | 测试：锚点回归、检查闸门、接口契约、源加载、Agent/MCP/Vault/Evolution |

## 环境变量

### 1. 基础运行与存储路径

| 变量 | 作用 |
|---|---|
| `LIFEHUB_DATA` | `demo`（默认）或 `real`。不带任何变量启动时绝不读真实数据 |
| `LIFEHUB_DATA_ROOT` | `real` 模式下的数据根目录，默认仓库根 |
| `LIFEHUB_STATE_DB` | 状态库路径；演示模式默认内存库，真实模式默认 `<data_root>/.lifehub/state.db` |
| `LIFEHUB_LEDGER_DB` | 真实模式下的收支 SQLite 库路径（如 `.lifehub/ledger.db`）；未设置时记账接口返回 `501` |
| `LIFEHUB_AGENT_DB` | Agent 运行库路径（对话、提案、记忆、文档索引、进化记录；演示模式默认内存库，真实模式默认与 `state.db` 同目录 `agent.db`） |
| `LIFEHUB_CACHE_DB` | L1–L4 可重建缓存库路径（默认与 `state.db` 同目录 `cache.db`；**永不纳入备份**） |
| `LIFEHUB_VAULT_DIR` | 轻量文档原件库（L4 CAS）存储目录（默认与 `state.db` 同目录 `vault/`；纳入备份） |
| `LIFEHUB_REPORTS_DIR` | 运行期网页上传归档报表的独立落盘目录，不污染只读 git 数据仓 |
| `LIFEHUB_STATEMENT_DIR` | 银行原始 `.eml` / `.html` / 加密账单留档目录 |
| `LIFEHUB_WEB_DIST` | 前端构建产物目录，默认 `apps/web/dist`；存在时由本服务同端口托管 |

### 2. 鉴权、安全与密码簿

| 变量 | 作用 |
|---|---|
| `LIFEHUB_ALLOW_LAN` | 设为 `1` 才允许监听非本机地址，只可放在可信内网 |
| `LIFEHUB_API_TOKEN` | 非回环请求或脚本访问 `/api/*` 的鉴权令牌（支持 `Bearer`、`X-API-Token`、`Basic`） |
| `LIFEHUB_REQUIRE_AUTH` | 设为 `1` 时强制所有 `/api/*` 鉴权（含本机反代流量），启用浏览器登录会话 |
| `LIFEHUB_AUTH_USER` / `LIFEHUB_AUTH_PASSWORD_HASH` | 单用户登录名（默认 `admin`）与 `scrypt` 密码哈希 |
| `LIFEHUB_COOKIE_SECURE` / `LIFEHUB_SESSION_DAYS` | 生产 HTTPS 下给会话 Cookie 加 `Secure` 属性；会话有效天数（默认 `30`） |
| `LIFEHUB_DISABLE_DOCS` / `LIFEHUB_TRUST_PROXY` | 生产公网关闭 `/api/docs` 与 `openapi.json`；信任本机反代传入的 `X-Real-IP` 做限流 |
| `LIFEHUB_VAULT_MASTER_KEY` | 账单加密密码簿 AES-256-GCM 主密钥（留空时自动生成 `.vault.key`） |
| `LIFEHUB_VISION_API_KEY` / `LIFEHUB_VISION_BASE_URL` / `LIFEHUB_VISION_MODEL` | 账单密码截图识别视觉模型（OpenAI 兼容接口） |

### 3. DeepSeek 与选车情报雷达

| 变量 | 作用 |
|---|---|
| `LIFEHUB_DEEPSEEK_API_KEY` / `LIFEHUB_DEEPSEEK_BASE_URL` | DeepSeek API 密钥与基址（默认 `https://api.deepseek.com`） |
| `LIFEHUB_DEEPSEEK_MODEL_ROUTINE` / `LIFEHUB_DEEPSEEK_MODEL_MONTHLY` | 常规巡检与每月大更新模型名（默认 `deepseek-flash`） |
| `LIFEHUB_DEEPSEEK_WEB_TOOLS` / `LIFEHUB_RADAR_SCHEDULER` | 是否声明官方联网搜索工具（默认 `1`）；是否启用内置定时调度（真实模式默认 `1`） |
| `LIFEHUB_RADAR_WEBHOOK_URL` | 高优车市情报推送 Webhook（飞书/企微/钉钉/Bark/通用 JSON） |

### 4. 银行对账单 IMAP 自动同步

| 变量 | 作用 |
|---|---|
| `LIFEHUB_MAIL_IMAP_HOST` / `LIFEHUB_MAIL_IMAP_PORT` / `LIFEHUB_MAIL_FOLDER` | 专用记账邮箱 IMAP 地址、SSL 端口（默认 `993`）与目录（默认 `INBOX`） |
| `LIFEHUB_MAIL_USER` / `LIFEHUB_MAIL_PASSWORD` | 专用记账邮箱账号与 IMAP 授权码 |
| `LIFEHUB_STATEMENT_SYNC_SCHEDULER` / `LIFEHUB_STATEMENT_SYNC_HOURS` | 是否启用定时拉取与每日巡检时刻（默认 `09:00,21:00`） |
| `LIFEHUB_STATEMENT_AI_CLASSIFY` / `LIFEHUB_STATEMENT_WEBHOOK_URL` | 未命中规则时是否调用 AI 建议分类；账单提醒 Webhook（留空复用雷达 Webhook） |

### 5. Agent 对话与 MCP Server

| 变量 | 作用 |
|---|---|
| `LIFEHUB_AGENT_API_KEY` / `LIFEHUB_AGENT_BASE_URL` | Agent 主力模型密钥与 OpenAI 兼容基址（默认回退 DeepSeek 配置） |
| `LIFEHUB_AGENT_MODEL_CHAT` / `LIFEHUB_AGENT_MODEL_COMPACTION` | 对话主力模型与会话增量压缩模型（默认 `deepseek-chat`） |
| `LIFEHUB_AGENT_LOCAL_BASE_URL` / `LIFEHUB_AGENT_LOCAL_MODEL` | 预留本地 P0 隐私推理节点地址与模型名（如家庭 Ollama/vLLM） |
| `LIFEHUB_AGENT_DAILY_BUDGET_CNY` / `LIFEHUB_AGENT_MONTHLY_BUDGET_CNY` / `LIFEHUB_AGENT_MAX_STEPS` | 每日/每月费用熔断上限（默认 `5.0` / `80.0` 元）与单轮最大工具步数（默认 `8`） |
| `LIFEHUB_MCP_HTTP_ENABLED` / `LIFEHUB_MCP_TOKEN` / `LIFEHUB_MCP_READONLY` | 是否开启远程 Streamable HTTP `/mcp` 端点、独立 Bearer 令牌及强制只读模式 |

### 6. 主动巡检与飞书机器人

| 变量 | 作用 |
|---|---|
| `LIFEHUB_PROACTIVE_SCHEDULER` / `LIFEHUB_PROACTIVE_WEBHOOK_URL` | 是否启用主动异常巡检与周报调度；推送 Webhook（留空复用雷达 Webhook） |
| `LIFEHUB_FEISHU_ENABLED` / `LIFEHUB_FEISHU_APP_ID` / `LIFEHUB_FEISHU_APP_SECRET` | 飞书机器人常驻对话与卡片审批开关及应用凭据 |
| `LIFEHUB_FEISHU_VERIFICATION_TOKEN` / `LIFEHUB_FEISHU_ENCRYPT_KEY` / `LIFEHUB_FEISHU_ALLOWED_OPEN_IDS` | 飞书事件校验令牌、可选签名密钥及允许访问的 `open_id` 白名单（逗号分隔） |

## 目录

```
lifehub/
  settings.py       运行配置与环境变量解析
  sources.py        源的结构定义与加载（全系统唯一读源文件的地方）
  core/             纯计算内核：finance 购车/贷款/现金流、scoring 评分、house 买房测算、plan 车房联动、tags 标签、classify 分类、aa_offset AA 冲抵、car_garage 用车手账、renovation 装修全案、radar 雷达测算、billing/ 全渠道账单解析、statements/ 银行对账单解析
  checks.py         检查闸门：按事项注册，只报告，不替你做决定
  auth.py           scrypt 密码哈希、登录限流与 HttpOnly 会话管理
  state.py          状态库：待办勾选、拍板结论、雷达/用车/装修工作区持久化与界面偏好
  backup.py         SQLite 在线备份与 vault/ 目录原子 tar.gz 归档轮转（state.db / ledger.db / agent.db / vault/）
  ledger.py         记账数据访问、全渠道账单入库与独立人工修订表 manual_edits
  ledger_demo.py    记账演示数据与多年全景演示生成（全部编造）
  ledger_import.py  归档报表导入器与真实余额勾稽
  bill_pipeline.py  全渠道混合账单上传、密码簿自动试解与 VLM 截图识别流水线
  mail_fetcher.py   IMAP 只读邮箱拉取器
  statement_sync.py 银行电子对账单定时同步与无损重解析调度
  radar.py          AI 车市情报雷达检索与调度器（含 radar_demo.py）
  agent/            Agent 运行时：SQLite 持久化、SSE 对话编排、增量压缩、费用预算熔断与溯源胶囊
  cache/            L0–L7 多级缓存：Epoch 失效总线、Singleflight 防击穿、L2 领域快照与大结果溢出分页
  tools/            统一工具网关与 Tier 0/1/2 权限分级注册表（Web Agent / MCP / IM 共享）
  mcp/              MCP Server（stdio 与 Streamable HTTP /mcp 传输层）
  proactive/        主动异常巡检引擎、重复订阅识别、每周复盘简报与定时调度
  im/               飞书机器人事件回调、私信会话路由与 Tier 2 交互审批卡片
  vault/            轻量文档原件库（L4 CAS 内容寻址、文本提取、SQLite FTS5 全文检索与健康指标提取）
  evolution/        受控自进化：人工纠错轨迹、周度 Skill 蒸馏、Eval 安全门禁与版本回滚
  edge/             L7 边缘计算节点（本地隐私模型推理机）健康探测与路由状态
  infra/            基础设施工具：统一 SQLite 连接配置（WAL / busy_timeout）与 AES-256-GCM 加密密码簿
  services/         跨模块业务编排服务层
  templates/        Prompt 与周报/工作区等静态模板资源
  contract.py       契约导出（固定演示基准日，导出可重复）
  api/
    schemas/        按模块拆分的 Pydantic 接口契约模型包（common / car / house / ledger / workspace / agent）
    routes/         按模块拆分的 FastAPI 路由（auth / overview / car / car_radar / car_garage / house / house_renovation / ledger / agent / im / system）
    ledger_manager.py 账本连接与热重载管理
    present.py      源数据到接口响应的展示映射
    main.py         FastAPI 应用装配、鉴权中间件、MCP 挂载与生命周期管理
  cli.py            命令行入口
demo/               演示数据，结构与真实数据一致，全部编造
tests/              测试
requirements.lock   锁定的运行时依赖清单（Dockerfile 使用）
Dockerfile          软路由 / 容器部署镜像
```

## 几条设计约定

- **源在 git，状态在库里。** 待办的“定义”在 `待办.yaml`，待办的“状态”在状态库，所以手机上能勾、重算不会丢。
- **源文件出错不崩。** 结构错误收进 `World.errors`，由 `/api/v1/checks` 和 `python -m lifehub check` 报出来。
- **锚点是数据。** `买车/锚点.yaml` 和 `房产/数据/购房方案.yaml` 里的 `anchors` 是页面上的已知数字；内核改了以后必须原样复现，否则 `check` 报 error、测试失败。
- **检查只报告。** 手填的购入分和阶梯对不上、红线超了、数据过期，都只列出来并标“待你定”，不自动改。
- **接口层不写公式。** `api/` 只做“源 → 契约”的搬运和取整。

## 记账接口的现状

记账接口在演示模式下使用内存编造流水（全部带“示例”字样）。真实模式下：
- 未配置 `LIFEHUB_LEDGER_DB` 时，记账接口返回 `501 ledger_not_connected`，`meta.ledgerConnected` 为 `false`。
- 配置 `LIFEHUB_LEDGER_DB`（例如指向 `.lifehub/ledger.db`）后，直接连接本地 SQLite 账本，并自动监听 `收支/报表/` 下的最新归档报表热重导，同时保留 `manual_edits` 中的全部人工修订和自定义分类规则；站内“重新勾稽”和“生成报表”在真实模式下返回 `501`（`capabilities.excel_report` / `review_pack` 为 `false`），由上游「消费核算」负责生成归档。

## 新增一个事项要改哪些地方

保持简单直接，不引入插件框架。新增事项（例如 `健康/`，`key: health`）只需改以下几处：

1. **数据源**：新建 `<事项名>/事项.yaml`（必需），其余 `数据/`、`待办.yaml`、`日志.yaml`、`结论.md`、`资料/` 按需创建；同步在 `apps/api/demo/` 建一份纯编造的对应演示目录。
2. **模型与装载**（`lifehub/sources.py`）：定义该事项的 Pydantic 模型，写一个 `_load_<key>_matter` 函数并注册进 `MATTER_LOADERS`。
3. **计算内核**（`lifehub/core/`）：把全部公式和业务口径写成纯函数并补单元测试。
4. **检查闸门**（`lifehub/checks.py`）：如有锚点或结构校验，写 `_check_<key>` 并注册进 `MATTER_CHECKERS`。
5. **总控台指标与接口**（`lifehub/api/routes/`）：在 `overview.py` 的 `MATTER_METRICS` 登记卡片指标；按需新增专属路由并在 `api/main.py` 挂载，同时补齐 `contract.py` 的 `EXAMPLES` 并运行 `python -m lifehub export-contract`。

## 部署（软路由 / Docker）

```bash
cd apps/api
docker build -t life-hub-api .
docker run --rm -p 8787:8787 \
  -v "$PWD/../../事实:/data/事实:ro" -v "$PWD/../../买车:/data/买车:ro" -v "$PWD/../../房产:/data/房产:ro" -v "$PWD/../../收支:/data/收支:ro" \
  -v "/opt/docker/lifehub-state:/state" \
  -e LIFEHUB_DATA=real -e LIFEHUB_DATA_ROOT=/data \
  -e LIFEHUB_ALLOW_LAN=1 -e LIFEHUB_API_TOKEN="替换为随机强令牌" \
  life-hub-api
```

镜像里不含任何数据：真实数据用只读卷挂进 `/data`，可写运行态目录挂进 `/state`（包含 `state.db`、`ledger.db`、`agent.db`、`cache.db`、`vault/`、`reports/`、`statements/`），容器重建不丢状态。真实模式启动或执行 `python -m lifehub backup` 时会自动用 SQLite 在线备份接口备份 `state.db`、`ledger.db`、`agent.db`，并按需将 `vault/` 原子打包归档到 `/state/backup/`（默认轮转保留最近 10 份；`cache.db` 为可重建缓存，永不纳入备份）。局域网访问必须显式传入 `LIFEHUB_ALLOW_LAN=1` 和 `LIFEHUB_API_TOKEN`（或启用 `LIFEHUB_REQUIRE_AUTH=1` 登录会话鉴权，写请求校验 `Origin`/`Referer` 防跨站）。
