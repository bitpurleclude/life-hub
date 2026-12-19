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
| `LIFEHUB_DATA=real python -m lifehub serve` | 读仓库根的真实数据 |
| `python -m lifehub check` | 检查闸门，查真实数据；加 `--demo` 查演示数据 |
| `python -m lifehub car-radar --mode routine` | 手动执行一次选车情报雷达联网检索（支持 `routine` / `monthly` 与 `--dry-run`） |
| `python -m lifehub export-contract` | 重新导出 `contracts/`（契约、示例响应、mock 索引） |
| `python -m pytest` | 测试：锚点回归、检查闸门、接口契约、源加载 |

环境变量：

| 变量 | 作用 |
|---|---|
| `LIFEHUB_DATA` | `demo`（默认）或 `real`。不带任何变量启动时绝不读真实数据 |
| `LIFEHUB_DATA_ROOT` | `real` 模式下的数据根目录，默认仓库根 |
| `LIFEHUB_STATE_DB` | 状态库文件。不给时演示模式用内存库，真实模式用数据根下 `.lifehub/state.db` |
| `LIFEHUB_LEDGER_DB` | 真实模式下的收支 SQLite 库路径（如 `.lifehub/ledger.db`）；未设置时记账接口返回 `501` |
| `LIFEHUB_WEB_DIST` | 前端构建产物目录，默认 `apps/web/dist`；存在就由本服务同端口托管 |
| `LIFEHUB_ALLOW_LAN` | 设为 `1` 才允许监听非本机地址（容器运行时也必须显式传入，不再写死在镜像里），只可放在可信内网 |
| `LIFEHUB_API_TOKEN` | 非本机回环请求访问 `/api/*` 所需的鉴权令牌（支持 `Authorization: Bearer`、`X-API-Token` 或 `Basic`）；开启局域网访问时必填 |

## 目录

```
lifehub/
  settings.py     运行配置
  sources.py      源的结构定义与加载（全系统唯一读源文件的地方）
  core/           计算内核：finance 购车/贷款/现金流对齐、scoring 评分、house 买房测算与拆分、plan 车房联动、tags 自动标签、classify 记账内容键与分类规则
  checks.py       检查闸门：按事项注册，只报告，不替你做决定
  state.py        状态库：待办的勾选、拍板结论与界面偏好
  backup.py       SQLite 在线备份与轮转（真实模式启动自动备份 state.db / ledger.db）
  ledger.py       记账数据访问与独立人工修订表 manual_edits
  ledger_demo.py  记账演示数据与多年全景演示生成（全部编造）
  ledger_import.py 归档报表导入器与真实余额勾稽
  contract.py     契约导出（固定演示基准日，导出可重复）
  api/            接口：schemas.py 是契约，routes/ 按模块分，ledger_manager.py 管热重载，main.py 装配鉴权与异常
  cli.py          命令行
demo/             演示数据，结构与真实数据一致，全部编造
tests/            测试
requirements.lock 锁定的运行时依赖清单（Dockerfile 使用）
Dockerfile        软路由用镜像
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

镜像里不含任何数据：真实数据用只读卷挂进 `/data`，可写状态库（`/state/state.db`）与账本库（`/state/ledger.db`）挂进 `/state`，容器重建不丢状态。真实模式启动时会自动用 SQLite 在线备份接口把两个库备份到 `/state/backup/`（默认保留最近 10 份）。局域网访问必须显式传入 `LIFEHUB_ALLOW_LAN=1` 和 `LIFEHUB_API_TOKEN`（回环地址免鉴权，写请求校验 `Origin`/`Referer` 防跨站）。
