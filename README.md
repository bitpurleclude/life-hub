# life-hub

一个「个人事实库（YAML）+ 本地计算内核（FastAPI）+ 决策工作台（Vue 3）」一体化的个人财务与重大生活决策系统，支持**代码开源、个人数据完全闭源独立管理**。

## 核心能力

- **全局总控台**：收支现金流趋势、待拍板清单、截止日倒计时与数据源新鲜度检查
- **买车决策台与用车手账（Car Garage）**：多维加权评分、品牌/车型金融贴息择优引擎、红线自动标签、AI 车市情报雷达、车房联动测算，以及提车筹备/随车配件/养车成本沙盘与周期维保手账
- **房产决策台与装修全案（House Renovation）**：多方案首付/公积金/商贷实时测算、自建购房方案持久化，以及毛坯规划/避坑清单/施工验收/意向清单工作区
- **收支账本与统一账单中心**：归档报表导入、人工修订无损保留、自定义分类规则引擎、招行/工行信用卡电子对账单解析、全渠道账单混合上传与 AES-256-GCM 加密密码簿
- **AI Agent 侧栏助手与 L0–L7 可观测缓存**：全局侧栏 SSE 流式对话、Tier 0/1/2 分级工具与权威变更审批提案、L0–L7 多级缓存与 Epoch 失效总线、费用熔断与观测面板
- **MCP Server（`stdio` 与 `/mcp`）**：支持本地 `stdio` 模式与远程 Streamable HTTP（`/mcp`）双通道接入外部 IDE/智能体，支持独立 Bearer 令牌与只读门禁
- **主动巡检、周报与飞书机器人**：异常消费/重复订阅自动巡检、每周复盘简报定时推送，以及飞书私信常驻对话与 Tier 2 交互审批卡片
- **轻量文档原件库（Document Vault）**：基于 L4 内容寻址（CAS）与 SQLite FTS5 全文检索，管理体检报告、保单等原件并自动追踪跨年健康指标趋势
- **受控自进化与边缘节点**：人工纠错轨迹蒸馏、Eval 安全门禁、Skill 版本审批与一键回滚，以及 L7 边缘节点（如本地隐私模型推理机）健康探测
- **数据闸门**：`lifehub check` 校验数据结构、口径一致性、回归锚点与数据新鲜度

## 快速开始（演示模式，1 分钟跑起）

> 不带任何环境变量启动时默认加载纯编造演示数据（`apps/api/demo/`），绝不触碰真实数据。

```bash
# 1. 初始化 Python 环境并启动后端（http://127.0.0.1:8787/api/docs）
bash apps/api/scripts/setup.sh
source .venv/bin/activate
cd apps/api
python -m lifehub serve

# 2. 另开终端启动前端开发服务器
cd apps/web
pnpm install
pnpm dev
```

## 绑定你的个人私有数据仓（代码开源 / 数据闭源）

推荐将个人数据放在**完全独立的 Private Git 仓库**（例如 `../life-hub-data`），与本代码仓物理隔离：

```bash
# 1. 一键生成个人数据仓模板（基于演示数据结构）
cd apps/api
python -m lifehub init-data ../../../life-hub-data

# 2. 初始化为独立的私有 Git 仓库（切勿推送到公开仓！）
cd ../../../life-hub-data
git init

# 3. 指向你的私有数据仓进行校验与启动
export LIFEHUB_DATA=real
export LIFEHUB_DATA_ROOT="$(pwd)"
export LIFEHUB_STATE_DB="$(pwd)/.lifehub/state.db"
export LIFEHUB_LEDGER_DB="$(pwd)/.lifehub/ledger.db"

cd ../life-hub/apps/api
python -m lifehub check
python -m lifehub serve
```

## 目录结构

| 目录 | 说明 |
|---|---|
| `apps/api/` | 后端 `lifehub` 包（数据装载、计算内核、检查闸门、FastAPI 接口、演示数据与测试） |
| `apps/web/` | 前端 Vue 3 + TypeScript 单页应用 |
| `contracts/` | OpenAPI 契约、示例响应与只读 Mock 服务 |
| `deploy/` | 双仓分离生产部署模板（systemd / Nginx / 参数化发布与备份脚本） |
| `docs/` | 前后端联调说明与模块架构文档 |

## 开发校验

```bash
git config core.hooksPath .githooks
cd apps/api
python -m lifehub check --demo
python -m pytest
```

生产环境双仓部署指南见 [deploy/README.md](deploy/README.md)。
