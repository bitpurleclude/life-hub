# life-hub

一个「个人事实库（YAML）+ 本地计算内核（FastAPI）+ 决策工作台（Vue 3）」一体化的个人财务与重大生活决策系统，支持**代码开源、个人数据完全闭源独立管理**。

## 核心能力

- **全局总控台**：收支现金流趋势、待拍板清单、截止日倒计时与数据源新鲜度检查
- **买车决策台**：多维加权评分、品牌/车型金融贴息择优引擎、红线自动标签、AI 车市情报雷达与车房联动测算
- **房产决策台**：多方案首付/公积金/商贷实时测算、自建购房方案持久化与装修预算工作台
- **收支账本**：归档报表导入、人工修订无损保留、自定义分类规则引擎、招行/工行信用卡电子对账单解析与双源共存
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
