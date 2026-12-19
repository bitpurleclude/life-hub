<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { useMutation, useQuery } from '@tanstack/vue-query'
import { Lock, Plus, Power, Trash2 } from 'lucide-vue-next'
import {
  createLedgerRule,
  deleteLedgerRule,
  fetchLedgerCategories,
  fetchLedgerRules,
  getErrorMessage,
  toggleLedgerRule,
} from '@/api'
import { LEDGER_QUERY_KEYS, useLedgerMutations } from '@/composables/useLedgerMutations'
import PageFrame from '@/framework/components/PageFrame.vue'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'

const { invalidateLedger } = useLedgerMutations()
const showAddForm = ref(false)
const notice = ref<{ tone: 'pine' | 'rust'; text: string } | null>(null)

const { data: rulesData, isLoading: rulesLoading, error: rulesError, refetch: refetchRules } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.rules,
  queryFn: fetchLedgerRules,
})

const { data: catData, isLoading: catLoading } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.categories,
  queryFn: fetchLedgerCategories,
})

const newRule = reactive({
  platform: 'any',
  scope: 'counterparty',
  pattern: '',
  category: '',
  note: '',
  priority: 80,
})

watch(
  catData,
  (val) => {
    if (val && val.items.length > 0 && !newRule.category) {
      newRule.category = val.items[0].name
    }
  },
  { immediate: true },
)

const createMutation = useMutation({
  mutationFn: createLedgerRule,
  onSuccess: () => {
    notice.value = { tone: 'pine', text: '已新增分类规则' }
    invalidateLedger()
    newRule.pattern = ''
    newRule.note = ''
    showAddForm.value = false
  },
  onError: (err) => {
    notice.value = { tone: 'rust', text: getErrorMessage(err) }
  },
})

const toggleMutation = useMutation({
  mutationFn: ({ id, enabled }: { id: number; enabled: boolean }) => toggleLedgerRule(id, enabled),
  onSuccess: () => {
    notice.value = null
    invalidateLedger()
  },
  onError: (err) => {
    notice.value = { tone: 'rust', text: getErrorMessage(err) }
  },
})

const deleteMutation = useMutation({
  mutationFn: (id: number) => deleteLedgerRule(id),
  onSuccess: () => {
    notice.value = { tone: 'pine', text: '已删除分类规则' }
    invalidateLedger()
  },
  onError: (err) => {
    notice.value = { tone: 'rust', text: getErrorMessage(err) }
  },
})

function submitRule() {
  if (!newRule.pattern.trim() || !newRule.category) return
  createMutation.mutate({
    platform: newRule.platform,
    scope: newRule.scope,
    pattern: newRule.pattern.trim(),
    category: newRule.category,
    note: newRule.note.trim(),
    priority: newRule.priority,
  })
}

function kindLabel(kind: string): string {
  if (kind === 'income') return '收入'
  if (kind === 'transfer') return '划转还款'
  return '支出'
}

function kindTone(kind: string) {
  if (kind === 'income') return 'pine' as const
  if (kind === 'transfer') return 'indigo' as const
  return 'rust' as const
}
</script>

<template>
  <PageFrame
    eyebrow="Ledger · Rules & Categories"
    title="规则与类目"
    subtitle="维护账单自动归类规则（新增、停用/启用、删除自定义规则）与统一收支类目表"
    :loading="(rulesLoading || catLoading) && (!rulesData || !catData)"
    :error="rulesError"
    :notice="notice"
    @retry="refetchRules()"
    @dismiss-notice="notice = null"
  >
    <template #actions>
      <button
        type="button"
        class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3.5 py-2 text-xs font-medium text-surface hover:bg-pine-hover cursor-pointer"
        @click="showAddForm = !showAddForm"
      >
        <Plus class="h-3.5 w-3.5" />
        {{ showAddForm ? '收起表单' : '新增规则' }}
      </button>
    </template>

    <template v-if="rulesData && catData">
      <SurfaceCard v-if="showAddForm">
        <h2 class="text-[15px] font-semibold text-ink mb-3.5">添加分类规则</h2>
        <form class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 text-xs" @submit.prevent="submitRule">
          <label class="space-y-1">
            <span class="text-ink-secondary">适用平台</span>
            <select
              v-model="newRule.platform"
              class="w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            >
              <option value="any">任意平台</option>
              <option value="alipay">支付宝</option>
              <option value="wechat">微信支付</option>
              <option value="bank">银行卡</option>
              <option value="jd">京东</option>
              <option value="meituan">美团</option>
            </select>
          </label>

          <label class="space-y-1">
            <span class="text-ink-secondary">匹配字段</span>
            <select
              v-model="newRule.scope"
              class="w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            >
              <option value="counterparty">对方</option>
              <option value="any">全部文本</option>
              <option value="item">商品</option>
              <option value="summary">摘要</option>
              <option value="pay">支付方式</option>
            </select>
          </label>

          <label class="space-y-1 lg:col-span-2">
            <span class="text-ink-secondary">匹配关键词（包含即命中）</span>
            <input
              v-model="newRule.pattern"
              type="text"
              required
              placeholder="如：示例书店"
              class="w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            />
          </label>

          <label class="space-y-1 lg:col-span-2">
            <span class="text-ink-secondary">目标类目</span>
            <select
              v-model="newRule.category"
              class="w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            >
              <option v-for="c in catData.items" :key="c.name" :value="c.name">
                {{ c.name }}（{{ kindLabel(c.kind) }}）
              </option>
            </select>
          </label>

          <label class="space-y-1">
            <span class="text-ink-secondary">优先级（小先匹配）</span>
            <input
              v-model.number="newRule.priority"
              type="number"
              min="0"
              max="1000"
              class="num w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            />
          </label>

          <label class="space-y-1 lg:col-span-2">
            <span class="text-ink-secondary">备注（可选）</span>
            <input
              v-model="newRule.note"
              type="text"
              placeholder="说明用途"
              class="w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            />
          </label>

          <div class="flex items-end gap-2 lg:col-span-3">
            <button
              type="submit"
              class="rounded-lg bg-pine px-4 py-2 text-xs font-medium text-surface hover:bg-pine-hover cursor-pointer disabled:opacity-50"
              :disabled="createMutation.isPending.value"
            >
              保存规则
            </button>
            <button
              type="button"
              class="rounded-lg border border-border bg-canvas px-3 py-2 text-xs text-ink-secondary hover:text-ink cursor-pointer"
              @click="showAddForm = false"
            >
              取消
            </button>
          </div>
        </form>
      </SurfaceCard>

      <SurfaceCard :padded="false">
        <div class="p-4 sm:p-5 border-b border-border flex items-center justify-between">
          <div>
            <h2 class="text-[15px] font-semibold text-ink">自动分类规则</h2>
            <p class="text-xs text-ink-muted mt-0.5">
              共 {{ rulesData.items.length }} 条规则 · 内置规则仅可停用，自定义规则可删除
            </p>
          </div>
        </div>
        <div class="overflow-x-auto">
          <table class="w-full min-w-[760px] border-collapse text-left text-[13px]">
            <thead>
              <tr class="bg-surface-muted/80 text-xs font-medium text-ink-secondary border-b border-border">
                <th class="py-2.5 pl-4 pr-3">优先级</th>
                <th class="py-2.5 px-3">平台 / 字段</th>
                <th class="py-2.5 px-3">关键词与备注</th>
                <th class="py-2.5 px-3">目标类目</th>
                <th class="py-2.5 px-3">状态</th>
                <th class="py-2.5 pl-3 pr-4 text-right">操作</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-border">
              <tr
                v-for="rule in rulesData.items"
                :key="rule.id"
                class="transition-colors"
                :class="rule.enabled ? 'hover:bg-surface-hover' : 'opacity-60 bg-surface-muted/35'"
              >
                <td class="py-2.5 pl-4 pr-3 num text-xs text-ink-muted">#{{ rule.priority }}</td>
                <td class="py-2.5 px-3 text-xs text-ink-secondary whitespace-nowrap">
                  <StatusBadge tone="slate">{{ rule.platformLabel }}</StatusBadge>
                  <span class="ml-1.5">{{ rule.scopeLabel }}</span>
                </td>
                <td class="py-2.5 px-3">
                  <code class="rounded bg-surface-muted px-1.5 py-0.5 text-xs text-ink">{{ rule.pattern }}</code>
                  <span v-if="rule.note" class="ml-2 text-xs text-ink-muted">{{ rule.note }}</span>
                </td>
                <td class="py-2.5 px-3">
                  <StatusBadge tone="indigo">{{ rule.category }}</StatusBadge>
                </td>
                <td class="py-2.5 px-3">
                  <div class="flex items-center gap-1.5">
                    <StatusBadge :tone="rule.enabled ? 'pine' : 'slate'" dot>
                      {{ rule.enabled ? '启用中' : '已停用' }}
                    </StatusBadge>
                    <StatusBadge v-if="rule.builtin" tone="slate">
                      <Lock class="h-2.5 w-2.5" />
                      内置
                    </StatusBadge>
                  </div>
                </td>
                <td class="py-2.5 pl-3 pr-4 text-right whitespace-nowrap">
                  <div class="inline-flex items-center gap-1.5">
                    <button
                      type="button"
                      class="inline-flex items-center gap-1 rounded-md border border-border bg-canvas px-2 py-1 text-xs text-ink-secondary hover:text-ink cursor-pointer"
                      @click="toggleMutation.mutate({ id: rule.id, enabled: !rule.enabled })"
                    >
                      <Power class="h-3 w-3" />
                      {{ rule.enabled ? '停用' : '启用' }}
                    </button>
                    <button
                      type="button"
                      :disabled="rule.builtin"
                      :title="rule.builtin ? '内置规则不能删除，只能停用' : '删除规则'"
                      class="inline-flex items-center gap-1 rounded-md border border-border bg-canvas px-2 py-1 text-xs text-rust hover:border-rust/40 hover:bg-rust-soft/40 cursor-pointer disabled:opacity-35 disabled:cursor-not-allowed"
                      @click="deleteMutation.mutate(rule.id)"
                    >
                      <Trash2 class="h-3 w-3" />
                      删除
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </SurfaceCard>

      <SurfaceCard :padded="false">
        <div class="p-4 sm:p-5 border-b border-border">
          <h2 class="text-[15px] font-semibold text-ink">收支类目表</h2>
          <p class="text-xs text-ink-muted mt-0.5">全站统一核算类目与口径说明（共 {{ catData.items.length }} 类）</p>
        </div>
        <div class="overflow-x-auto">
          <table class="w-full min-w-[520px] border-collapse text-left text-[13px]">
            <thead>
              <tr class="bg-surface-muted/80 text-xs font-medium text-ink-secondary border-b border-border">
                <th class="py-2.5 pl-4 pr-3">排序</th>
                <th class="py-2.5 px-3">类目名称</th>
                <th class="py-2.5 px-3">收支方向</th>
                <th class="py-2.5 pl-3 pr-4">口径说明</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-border">
              <tr v-for="cat in catData.items" :key="cat.name" class="hover:bg-surface-hover">
                <td class="py-2.5 pl-4 pr-3 num text-xs text-ink-muted">{{ cat.displayOrder + 1 }}</td>
                <td class="py-2.5 px-3 font-medium text-ink">{{ cat.name }}</td>
                <td class="py-2.5 px-3">
                  <StatusBadge :tone="kindTone(cat.kind)">{{ kindLabel(cat.kind) }}</StatusBadge>
                </td>
                <td class="py-2.5 pl-3 pr-4 text-xs text-ink-secondary">{{ cat.note || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </SurfaceCard>
    </template>
  </PageFrame>
</template>
