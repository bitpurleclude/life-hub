import type { Component } from 'vue'
import type { RouteRecordRaw } from 'vue-router'
import {
  Activity,
  Calculator,
  CalendarDays,
  Car,
  Compass,
  Home,
  KeyRound,
  LayoutDashboard,
  Paintbrush,
  PieChart,
  ReceiptText,
  Scale,
  SlidersHorizontal,
  Wallet,
} from 'lucide-vue-next'

/**
 * 全站模块注册中心（Framework-Driven Module Registry）
 *
 * 支持两级结构：
 * 1. 一级模块展示在桌面端左侧栏与移动端抽屉；
 * 2. 带 `children` 的工作台（如“汽车台”“房产台”“收支账本”）由通用 `WorkspaceShell` 自动渲染二级内页 Tab，
 *    未来新增“保险台”“健康台”等只需在此处追加配置即可自动生成路由与导航。
 */

export type NavGroupKey = 'global' | 'workspaces'

export type ModuleBadgeKey = 'pendingConfirmCount'

export interface AppSubModuleDef {
  name: string
  path: string
  title: string
  shortTitle?: string
  icon: Component
  badgeKey?: ModuleBadgeKey
  component: () => Promise<Component>
}

export interface AppModuleDef {
  name: string
  path: string
  title: string
  shortTitle?: string
  workspaceSubtitle?: string
  group: NavGroupKey
  icon: Component
  badgeKey?: ModuleBadgeKey
  component?: () => Promise<Component>
  redirect?: string
  children?: AppSubModuleDef[]
}

export interface NavGroupDef {
  key: NavGroupKey
  label: string
  pathPrefix?: string
}

export const MODULE_PATHS = {
  dashboard: '/',
  agentObservability: '/agent/observability',
  car: '/car',
  carDecision: '/car/select',
  carSelect: '/car/select',
  carGarage: '/car/garage',
  house: '/house',
  houseDecision: '/house/plan',
  housePlan: '/house/plan',
  houseRenovation: '/house/renovation',
  ledger: '/ledger',
  ledgerOverview: '/ledger/overview',
  ledgerCalendar: '/ledger/calendar',
  ledgerMonthly: '/ledger/overview',
  ledgerTransactions: '/ledger/transactions',
  ledgerTrips: '/ledger/trips',
  ledgerPending: '/ledger/transactions?view=pending',
  ledgerTransfers: '/ledger/transactions?view=transfers',
  ledgerManage: '/ledger/manage',
  ledgerImport: '/ledger/manage?tab=import',
  ledgerRules: '/ledger/manage?tab=rules',
} as const

export const NAV_GROUPS: NavGroupDef[] = [
  { key: 'global', label: '全局' },
  { key: 'workspaces', label: '专题工作台' },
]

const WorkspaceShellLoader = () => import('@/framework/components/WorkspaceShell.vue')

export const APP_MODULES: AppModuleDef[] = [
  {
    name: 'dashboard',
    path: MODULE_PATHS.dashboard,
    title: '总控台',
    shortTitle: '总控',
    group: 'global',
    icon: LayoutDashboard,
    component: () => import('@/views/DashboardView.vue'),
  },
  {
    name: 'agent-observability',
    path: MODULE_PATHS.agentObservability,
    title: '智能体观测',
    shortTitle: '观测',
    group: 'global',
    icon: Activity,
    component: () => import('@/views/agent/AgentObservabilityView.vue'),
  },
  {
    name: 'car-workspace',
    path: MODULE_PATHS.car,
    title: '汽车台',
    shortTitle: '汽车台',
    workspaceSubtitle: '选车决策 · 提车筹备 · 养车手账全周期',
    group: 'workspaces',
    icon: Car,
    redirect: MODULE_PATHS.carSelect,
    children: [
      {
        name: 'car-select',
        path: MODULE_PATHS.carSelect,
        title: '选车决策',
        shortTitle: '选车',
        icon: Scale,
        component: () => import('@/views/decisions/CarDecisionView.vue'),
      },
      {
        name: 'car-garage',
        path: MODULE_PATHS.carGarage,
        title: '用车手账',
        shortTitle: '用车',
        icon: KeyRound,
        component: () => import('@/views/car/CarGarageView.vue'),
      },
    ],
  },
  {
    name: 'house-workspace',
    path: MODULE_PATHS.house,
    title: '房产台',
    shortTitle: '房产台',
    workspaceSubtitle: '购房测算 · 装修规划 · 安居全周期',
    group: 'workspaces',
    icon: Home,
    redirect: MODULE_PATHS.housePlan,
    children: [
      {
        name: 'house-plan',
        path: MODULE_PATHS.housePlan,
        title: '购房测算',
        shortTitle: '购房',
        icon: Calculator,
        component: () => import('@/views/decisions/HouseDecisionView.vue'),
      },
      {
        name: 'house-renovation',
        path: MODULE_PATHS.houseRenovation,
        title: '装修全案',
        shortTitle: '装修',
        icon: Paintbrush,
        component: () => import('@/views/house/HouseRenovationView.vue'),
      },
    ],
  },
  {
    name: 'ledger-workspace',
    path: MODULE_PATHS.ledger,
    title: '收支账本',
    shortTitle: '账本',
    workspaceSubtitle: '总览与月度分析 · 全景日历 · 交易核验 · 导入与规则',
    group: 'workspaces',
    icon: Wallet,
    badgeKey: 'pendingConfirmCount',
    redirect: MODULE_PATHS.ledgerOverview,
    children: [
      {
        name: 'ledger-overview',
        path: MODULE_PATHS.ledgerOverview,
        title: '总览分析',
        shortTitle: '总览分析',
        icon: PieChart,
        component: () => import('@/views/ledger/LedgerOverviewView.vue'),
      },
      {
        name: 'ledger-calendar',
        path: MODULE_PATHS.ledgerCalendar,
        title: '全景日历',
        shortTitle: '全景日历',
        icon: CalendarDays,
        component: () => import('@/views/ledger/LedgerCalendarView.vue'),
      },
      {
        name: 'ledger-transactions',
        path: MODULE_PATHS.ledgerTransactions,
        title: '交易明细',
        shortTitle: '明细核验',
        icon: ReceiptText,
        badgeKey: 'pendingConfirmCount',
        component: () => import('@/views/ledger/LedgerTransactionsView.vue'),
      },
      {
        name: 'ledger-trips',
        path: MODULE_PATHS.ledgerTrips,
        title: '旅行账本',
        shortTitle: '旅行账本',
        icon: Compass,
        component: () => import('@/views/ledger/LedgerTripsView.vue'),
      },
      {
        name: 'ledger-manage',
        path: MODULE_PATHS.ledgerManage,
        title: '导入与规则',
        shortTitle: '导入规则',
        icon: SlidersHorizontal,
        component: () => import('@/views/ledger/LedgerManageView.vue'),
      },
    ],
  },
]

export function findParentWorkspace(path: string): AppModuleDef | null {
  return (
    APP_MODULES.find(
      (m) =>
        Boolean(m.children?.length) &&
        (path === m.path || path.startsWith(`${m.path}/`)),
    ) ?? null
  )
}

export function findModuleTitle(path: string): string | null {
  for (const m of APP_MODULES) {
    if (m.children?.length) {
      const child = m.children.find((c) => c.path === path || path.startsWith(`${c.path}/`))
      if (child) return `${m.title} · ${child.title}`
    }
    if (m.path === path) return m.title
  }
  return null
}

export function isWorkspaceRoute(path: string): boolean {
  return findParentWorkspace(path) !== null
}

export function buildRoutesFromRegistry(): RouteRecordRaw[] {
  const routes: RouteRecordRaw[] = []

  for (const m of APP_MODULES) {
    if (m.children?.length) {
      routes.push({
        path: m.path,
        name: m.name,
        component: WorkspaceShellLoader,
        redirect: m.redirect ?? m.children[0].path,
        meta: {
          title: m.title,
          group: m.group,
        },
        children: m.children.map((c) => {
          const rel = c.path.startsWith(`${m.path}/`) ? c.path.slice(m.path.length + 1) : c.path
          return {
            path: rel,
            name: c.name,
            component: c.component,
            meta: {
              title: `${m.title} · ${c.title}`,
              group: m.group,
            },
          }
        }),
      })
    } else if (m.component) {
      routes.push({
        path: m.path,
        name: m.name,
        component: m.component,
        meta: {
          title: m.title,
          group: m.group,
        },
      })
    }
  }

  // 向后兼容旧路由地址（含总控台、书签及外部跳转）
  routes.push(
    { path: '/decisions/car', redirect: MODULE_PATHS.carSelect },
    { path: '/decisions/house', redirect: MODULE_PATHS.housePlan },
    {
      path: '/ledger/monthly',
      redirect: (to) => ({ path: MODULE_PATHS.ledgerOverview, query: to.query }),
    },
    {
      path: '/ledger/pending',
      redirect: (to) => ({
        path: MODULE_PATHS.ledgerTransactions,
        query: { ...to.query, view: 'pending' },
      }),
    },
    {
      path: '/ledger/transfers',
      redirect: (to) => ({
        path: MODULE_PATHS.ledgerTransactions,
        query: { ...to.query, view: 'transfers' },
      }),
    },
    {
      path: '/ledger/import',
      redirect: (to) => ({
        path: MODULE_PATHS.ledgerManage,
        query: { ...to.query, tab: 'import' },
      }),
    },
    {
      path: '/ledger/rules',
      redirect: (to) => ({
        path: MODULE_PATHS.ledgerManage,
        query: { ...to.query, tab: 'rules' },
      }),
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  )

  return routes
}

export function getModulesByGroup(group: NavGroupKey): AppModuleDef[] {
  return APP_MODULES.filter((m) => m.group === group)
}
