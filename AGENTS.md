# life-hub · AI 协作规范（公开代码仓）

> **安全红线：本仓库是公开开源代码仓。严禁向本仓库写入任何真实的个人财务数字、账单文件、银行卡/邮箱凭据、公网服务器 IP/端口、真实地名或个人意向清单。**

## 仓库边界

- 本仓库仅包含通用代码、契约、纯编造演示数据（`apps/api/demo/`）、文档与参数化部署模板。
- 真实个人数据存放在独立的私有数据仓，通过 `LIFEHUB_DATA_ROOT` 环境变量或 `--data-root` 参数挂载。

## 架构约定

- **公式只在 `apps/api/lifehub/core/` 里写**，接口层与前端不重复编写计算公式。
- **演示数据必须 100% 编造**：`apps/api/demo/` 与 `contracts/examples/` 严禁出现真实人名、地名、服务器地址或个人真实财务数字。
- **改接口必须同步契约**：修改 API Schema 后在 `apps/api/` 执行 `python -m lifehub export-contract`。
- **提交前校验**：
  - 后端：`python -m lifehub check --demo` 与 `python -m pytest` 全过；
  - 前端：`pnpm typecheck`、`pnpm test`、`pnpm build` 通过；
  - 建议启用钩子：`git config core.hooksPath .githooks`。
