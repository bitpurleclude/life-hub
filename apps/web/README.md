# life-hub 前端（`apps/web`）

单用户家庭内网个人事务与财务手账前端，基于 Vue 3 + Vite + TypeScript + Tailwind CSS v4 + TanStack Query for Vue + Vue Router 构建，产物为纯静态文件（无 SSR、无登录鉴权）。

## 快速启动与联调

### 1. 启动后端（二选一）

- **方式 A：只读 Mock（只要 Node，读接口均可用，写操作返回 501）**
  ```bash
  node contracts/mock/server.mjs
  ```
- **方式 B：后端演示模式（推荐，读写、筛选分页、重算全可用）**
  ```bash
  cd apps/api
  python -m lifehub serve
  ```
- **方式 C：后端真实模式（读仓库真实数据，静态构建后同端口托管）**
  ```bash
  cd apps/api
  LIFEHUB_DATA=real python -m lifehub serve
  ```

### 2. 启动前端开发服务器

```bash
cd apps/web
pnpm install
pnpm dev
```

默认访问地址：`http://localhost:5187`（已绑定 `0.0.0.0:5187` 避开默认 `5173`，WSL 下 Windows 浏览器和局域网手机均可直接访问，`/api` 自动代理到 `http://127.0.0.1:8787`）。

### 常用命令

| 命令 | 说明 |
|---|---|
| `pnpm dev` | 启动 Vite 开发服务器（`/api` 代理至 `http://127.0.0.1:8787`） |
| `pnpm gen:api` | 从 `contracts/openapi.json` 重新生成 `src/api/schema.d.ts` |
| `pnpm typecheck` | 运行 `vue-tsc -b --noEmit` 类型检查 |
| `pnpm build` | 类型检查并构建纯静态产物至 `dist/`（可由后端同端口直接托管） |
| `pnpm preview` | 本地预览 `dist/` 静态产物 |

## 目录结构

```text
apps/web/
├── DESIGN.md                 # 设计语言规范（澄纸 · Editorial Financial Ledger）
├── README.md                 # 本说明文档
├── index.html                # SPA 入口
├── vite.config.ts            # Vite 配置（/api -> 127.0.0.1:8787）
├── pnpm-workspace.yaml       # pnpm 构建脚本白名单
└── src/
    ├── api/
    │   ├── schema.d.ts       # 由 openapi-typescript 自动生成的契约类型（禁止手写）
    │   └── index.ts          # 唯一数据访问入口模块（全部走 /api/v1）
    ├── framework/            # 配置驱动应用框架（后续新增事项/页面的统一底座）
    │   ├── modules.ts        # 全站模块与导航唯一注册中心（自动生成路由/侧栏/移动导航）
    │   └── components/       # PageFrame / KpiGrid / DataTable / FilterBar / DetailDrawer
    ├── components/
    │   ├── charts/           # 轻量原生 SVG 图表组件（零重型图表库依赖）
    │   ├── layout/           # AppShell（桌面侧栏 + 移动端顶栏/底栏/抽屉）
    │   └── ui/               # 基础组件（SurfaceCard / MetricCard / StatusBadge / ApiStateBanner）
    ├── router/               # Vue Router 路由表（11 页，按需懒加载）
    ├── styles/
    │   └── tokens.css        # Tailwind v4 @theme 设计令牌与全局样式
    ├── types/
    │   └── index.ts          # 从 schema.d.ts 导出的语义别名
    ├── utils/
    │   └── format.ts         # 金额、日期、百分比统一格式化工具
    └── views/                # 各业务页面（总控台 / 买车 / 房产 / 收支 8 页）
```

## 开发约定

1. **单一数据入口 & 自动生成类型**：页面与组件只能调用 `src/api/index.ts` 暴露的异步函数；后端更新 `contracts/openapi.json` 后运行 `pnpm gen:api` 更新 `src/api/schema.d.ts`。
2. **设计令牌约束**：所有配色、字体、圆角与间距遵循 [DESIGN.md](./DESIGN.md) 与 `src/styles/tokens.css`，数值类文案附加 `.num` 类启用等宽数字。
3. **账本未并入优雅降级**：真实模式下当后端返回 `501 ledger_not_connected` 时，收支页面展示清晰的未接入提示卡，其余决策与总控台模块正常运作。
