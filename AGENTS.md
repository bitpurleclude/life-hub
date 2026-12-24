# life-hub · AI 协作规范（公开代码仓）

> **安全红线：本仓库是公开开源代码仓。严禁向本仓库（含代码、测试、演示数据、契约示例、部署脚本、文档、提交信息）写入任何真实的个人财务数字、账单文件、银行卡/邮箱凭据、个人真实邮箱、公网服务器 IP/端口/主机别名、真实地名或个人意向清单。**

## 首次进入必读：双仓分离架构

本项目采用**「开源代码仓 + 闭源个人数据仓」双仓物理分离**架构：

- **本仓库（公开代码仓）**：仅存放通用后端（`apps/api/`）、前端（`apps/web/`）、接口契约（`contracts/`）、纯编造演示数据（`apps/api/demo/`）、架构文档（`docs/`）与参数化部署模板（`deploy/`）。
- **私有数据仓（独立 Private 仓库）**：存放个人 `事实/`、`买车/`、`房产/`、`收支/` 等源数据，运行期通过环境变量 `LIFEHUB_DATA_ROOT` 或 `--data-root` 挂载，**绝不合并进本仓库**。
- **本机私有上下文（仅限开发者本机）**：如果仓库根目录存在未入库的 `.lifehub.local.md`（已在 `.gitignore` 中忽略），AI 在开始开发、联调或部署前**应先读取该文件**以获知本机双仓目录与发布配置；但**严禁**将 `.lifehub.local.md` 或 `deploy/.deploy.env` 中的任何私人路径、账号或服务器信息写入本仓库的受跟踪文件或提交记录中。

## 架构与数据边界

- **公式只在 `apps/api/lifehub/core/` 里写**，接口层（`apps/api/lifehub/api/`）与前端（`apps/web/`）不重复编写计算公式。
- **演示数据与测试必须 100% 虚构**：`apps/api/demo/`、`contracts/examples/` 与 `apps/api/tests/` 严禁出现真实人名、真实地名、真实服务器地址（示例 IP 请使用 RFC 5737 保留段如 `203.0.113.10`）或个人真实财务数字。
- **新增业务能力须同时支持演示模式与真实模式**：凡涉及地域、车型画像、预算、服务器地址等个人偏好项，一律从数据仓 YAML 或环境变量读取，禁止写死在代码或前端文案中。
- **改接口必须同步契约**：修改 API Schema 或路由后，在 `apps/api/` 执行 `python -m lifehub export-contract`，并按需更新前端生成类型 `apps/web/src/api/schema.d.ts`。

## 双仓常用命令速查

### 1. 演示模式开发与自检（不触碰任何个人数据）
```bash
# 首次初始化（在仓库根）
git config core.hooksPath .githooks
bash apps/api/scripts/setup.sh

# 后端演示服务（默认只读 apps/api/demo/，监听 127.0.0.1:8787）
cd apps/api && ../../.venv/bin/python -m lifehub serve

# 后端校验与单测
cd apps/api && ../../.venv/bin/python -m lifehub check --demo && ../../.venv/bin/python -m pytest -q

# 前端校验与构建
cd apps/web && pnpm typecheck && pnpm test && pnpm build
```

### 2. 联动本地私有数据仓调试与校验
```bash
# 对独立私有数据仓跑检查闸门
cd apps/api
../../.venv/bin/python -m lifehub check --data-root <你的私有数据仓路径>

# 挂载真实数据与本地账本启动服务
LIFEHUB_DATA=real \
LIFEHUB_DATA_ROOT=<你的私有数据仓路径> \
LIFEHUB_STATE_DB=<你的私有数据仓路径>/.lifehub/state.db \
LIFEHUB_LEDGER_DB=<你的私有数据仓路径>/.lifehub/ledger.db \
../../.venv/bin/python -m lifehub serve
```

### 3. 双仓生产部署与备份
- 生产服务器采用双目录只读布局：`/opt/lifehub/app`（本公开代码仓）+ `/opt/lifehub/data`（私有数据仓），运行期 SQLite 与上传文件统一落在 `/var/lib/lifehub`。
- 本机通过未入库的 `deploy/.deploy.env`（按 `deploy/deploy.env.example` 创建）提供服务器参数：
  - 一键发布（本地 `check` → `pnpm build` → 服务器双仓 `git pull --ff-only` → 同步 `web-dist` → 重启与冒烟）：`bash deploy/deploy.sh`
  - 拉回云端数据库备份：`bash deploy/pull-backup.sh`

## 提交与交付规范

- 提交前确保 `.githooks/pre-commit`（`check --demo`、`pytest`、以及涉及前端/契约时的 `pnpm typecheck` 与 `pnpm test`）全部通过。
- 每个逻辑变更一次提交，严禁 `git add -A`，提交前务必用 `git diff --cached` 确认未混入 `.deploy.env`、`.lifehub.local.md` 或任何个人隐私信息。
- **默认一站式交付（直接推送并部署）**：完成需求且通过全部检查、契约同步与单测后，直接按逻辑提交、`git pull --rebase && git push origin main`；若本机已配置 `deploy/.deploy.env`，直接顺手执行 `bash deploy/deploy.sh` 完成同步上线与冒烟验收，无需分开停顿询问（除非用户明确要求暂不推送或暂不部署）。
- **工作树（worktree）自动合并**：若任务在独立 `git worktree` 中完成，无需等待人工检查即可直接基于最新 `origin/main` 变基、跑通全部检查与单测后提交并推送到 `main`；若主仓正被并行会话修改，勿覆盖主仓改动，直接在工作树完成校验、提交与推送后再同步主仓与部署。
