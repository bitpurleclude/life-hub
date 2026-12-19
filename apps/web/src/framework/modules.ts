import type { Component } from 'vue'
import type { RouteRecordRaw } from 'vue-router'
import {
  ArrowLeftRight,
  Calculator,
  CalendarDays,
  Car,
  CheckSquare,
  Home,
  KeyRound,
  LayoutDashboard,
  Paintbrush,
  PieChart,
  ReceiptText,
  Scale,
  SlidersHorizontal,
  UploadCloud,
  Wallet,
} from 'lucide-vue-next'

/**
 * 全站模块注册中心（Framework-Driven Module Registry）
 *
 * 支持两级结构：
 * 1. 一级模块展示在桌面端左侧栏与移动端抽屉；
 * 2. 带 `children` 的专题工作台（如“房产台”“汽车台”）由通用 `WorkspaceShell` 自动渲染二级内页 Tab，
 *    未来新增“居住档案”“保险台”“健康台”等只需在此处追加配置即可自动生成路由与导航。
 */

export type NavGroupKey = 'global' | 'workspaces' | 'ledger' | 'ledgerOps'

export interface AppSubModuleDef {
  name: string
  path: string
  title: string
  shortTitle?: string
  icon: Component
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
  badgeKey?: 'pendingConfirmCount'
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
  car: '/car',
  carDecision: '/car/select',
  carSelect: '/car/select',
  carGarage: '/car/garage',
  house: '/house',
  houseDecision: '/house/plan',
  housePlan: '/house/plan',
  houseRenovation: '/house/renovation',
  ledgerOverview: '/ledger/overview',
  ledgerCalendar: '/ledger/calendar',
  ledgerMonthly: '/ledger/monthly',
  ledgerTransactions: '/ledger/transactions',
  ledgerPending: '/ledger/pending',
  ledgerTransfers: '/ledger/transfers',
  ledgerImport: '/ledger/import',
  ledgerRules: '/ledger/rules',
} as const

export const NAV_GROUPS: NavGroupDef[] = [
  { key: 'global', label: '全局' },
  { key: 'workspaces', label: '专题工作台' },
  { key: 'ledger', label: '收支账本', pathPrefix: '/ledger' },
  { key: 'ledgerOps', label: '账本运维', pathPrefix: '/ledger' },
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
    name: 'ledger-overview',
    path: MODULE_PATHS.ledgerOverview,
    title: '收支总览',
    shortTitle: '总览',
    group: 'ledger',
    icon: Wallet,
    component: () => import('@/views/ledger/LedgerOverviewView.vue'),
  },
  {
    name: 'ledger-calendar',
    path: MODULE_PATHS.ledgerCalendar,
    title: '全景日历',
    shortTitle: '全景',
    group: 'ledger',
    icon: CalendarDays,
    component: () => import('@/views/ledger/LedgerCalendarView.vue'),
  },
  {
    name: 'ledger-monthly',
    path: MODULE_PATHS.ledgerMonthly,
    title: '月度分析',
    shortTitle: '月度',
    group: 'ledger',
    icon: PieChart,
    component: () => import('@/views/ledger/LedgerMonthlyView.vue'),
  },
  {
    name: 'ledger-transactions',
    path: MODULE_PATHS.ledgerTransactions,
    title: '交易明细',
    shortTitle: '明细',
    group: 'ledger',
    icon: ReceiptText,
    component: () => import('@/views/ledger/LedgerTransactionsView.vue'),
  },
  {
    name: 'ledger-pending',
    path: MODULE_PATHS.ledgerPending,
    title: '待确认归类',
    shortTitle: '待确认',
    group: 'ledger',
    icon: CheckSquare,
    badgeKey: 'pendingConfirmCount',
    component: () => import('@/views/ledger/LedgerPendingView.vue'),
  },
  {
    name: 'ledger-transfers',
    path: MODULE_PATHS.ledgerTransfers,
    title: '划转与还款',
    shortTitle: '划转还款',
    group: 'ledgerOps',
    icon: ArrowLeftRight,
    component: () => import('@/views/ledger/LedgerTransfersView.vue'),
  },
  {
    name: 'ledger-import',
    path: MODULE_PATHS.ledgerImport,
    title: '账单导入',
    shortTitle: '导入',
    group: 'ledgerOps',
    icon: UploadCloud,
    component: () => import('@/views/ledger/LedgerImportView.vue'),
  },
  {
    name: 'ledger-rules',
    path: MODULE_PATHS.ledgerRules,
    title: '规则与类目',
    shortTitle: '规则',
    group: 'ledgerOps',
    icon: SlidersHorizontal,
    component: () => import('@/views/ledger/LedgerRulesView.vue'),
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

  // 向后兼容旧路由地址
  routes.push(
    { path: '/decisions/car', redirect: MODULE_PATHS.carSelect },
    { path: '/decisions/house', redirect: MODULE_PATHS.housePlan },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  )

  return routes
}

export function getModulesByGroup(group: NavGroupKey): AppModuleDef[] {
  return APP_MODULES.filter((m) => m.group === group)
}
