<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { Building2, Check, Copy, Home, Loader2, SlidersHorizontal } from 'lucide-vue-next'
import ModalDialog from '@/framework/components/ModalDialog.vue'
import { formatDeedTaxLabel, type HousePolicyMeta, type ScenarioModalMode, type ScenarioTemplateKind } from './types'

const props = withDefaults(
  defineProps<{
    open: boolean
    mode: ScenarioModalMode
    initialName?: string
    initialNote?: string
    policy?: HousePolicyMeta | null
    isSaving?: boolean
    errorMessage?: string | null
  }>(),
  {
    initialName: '',
    initialNote: '',
    policy: null,
    isSaving: false,
    errorMessage: null,
  },
)

const emit = defineEmits<{
  close: []
  submit: [payload: { name: string; note: string; templateKind: ScenarioTemplateKind }]
}>()

const name = ref('')
const note = ref('')
const templateKind = ref<ScenarioTemplateKind>('current')
const validationError = ref<string | null>(null)
const nameInputEl = ref<HTMLInputElement | null>(null)

interface TemplateOption {
  kind: ScenarioTemplateKind
  title: string
  desc: string
}

const templateOptions = computed<readonly TemplateOption[]>(() => {
  const policy = props.policy
  const deedTaxText = formatDeedTaxLabel(policy?.deedTaxRate)
  if (policy) {
    const downPct = (policy.minDownRatio * 100).toFixed(1).replace(/\.0$/, '')
    const fundDirectText = policy.directDownPaymentNewHome ? '支持公积金直付 · ' : ''
    return [
      {
        kind: 'current',
        title: '基于当前参数',
        desc: '沿用此刻工作台里的价格 / 首付 / 费用项',
      },
      {
        kind: 'new_home',
        title: '标准新房预设',
        desc: `沿用当前房价 · ${downPct}% 首付 · 最长 ${policy.maxYearsNew} 年 · ${fundDirectText}含${deedTaxText}/维修资金/装修/家具/应急金`,
      },
      {
        kind: 'second_hand',
        title: '标准二手房预设',
        desc: `沿用当前房价 · ${downPct}% 首付 · 最长 ${policy.maxYearsSecondHand} 年 · 含${deedTaxText}/中介费/家具补充/应急金，不含维修资金与硬装`,
      },
    ]
  }
  return [
    {
      kind: 'current',
      title: '基于当前参数',
      desc: '沿用此刻工作台里的价格 / 首付 / 费用项',
    },
    {
      kind: 'new_home',
      title: '标准新房预设',
      desc: '沿用当前房价，按政策首付比例与新房贷款年限生成 · 含契税/维修资金/装修/家具/应急金',
    },
    {
      kind: 'second_hand',
      title: '标准二手房预设',
      desc: '沿用当前房价，按政策首付比例与二手房贷款年限生成 · 含契税/中介费/家具补充/应急金，不含维修资金与硬装',
    },
  ]
})

const modalTitle = computed(() => {
  if (props.mode === 'create') return '新建自建购房方案'
  if (props.mode === 'saveAs') return '另存为新方案'
  return '编辑方案信息'
})

const modalSubtitle = computed(() => {
  if (props.mode === 'create') return '选择一个起点模板并命名，创建后可在工作台随时微调参数'
  if (props.mode === 'saveAs') return '将当前工作台里的价格、贷款和首付外费用保存为独立方案'
  return '修改该自建方案的名称与备注说明'
})

const submitLabel = computed(() => {
  if (props.mode === 'create') return '创建方案'
  if (props.mode === 'saveAs') return '另存方案'
  return '保存修改'
})

const trimmedName = computed(() => name.value.trim())

function requestClose() {
  if (props.isSaving) return
  emit('close')
}

function handleSubmit() {
  if (props.isSaving) return
  if (!trimmedName.value) {
    validationError.value = '请输入方案名称'
    nameInputEl.value?.focus()
    return
  }
  validationError.value = null
  emit('submit', {
    name: trimmedName.value,
    note: note.value.trim(),
    templateKind: props.mode === 'create' ? templateKind.value : 'current',
  })
}

watch(
  () => props.open,
  async (isOpen) => {
    if (isOpen) {
      name.value = props.initialName ?? ''
      note.value = props.initialNote ?? ''
      templateKind.value = 'current'
      validationError.value = null
      await nextTick()
      nameInputEl.value?.focus()
      if (props.mode === 'edit' || props.mode === 'saveAs') {
        nameInputEl.value?.select()
      }
    }
  },
  { immediate: true },
)
</script>

<template>
  <ModalDialog
    :open="open"
    :title="modalTitle"
    :subtitle="modalSubtitle"
    max-width-class="max-w-[500px]"
    :close-on-backdrop="!isSaving"
    :close-on-esc="!isSaving"
    @close="requestClose"
  >
    <form class="space-y-4 text-xs" @submit.prevent="handleSubmit">
          <!-- Create mode template selector -->
          <div v-if="mode === 'create'" class="space-y-2">
            <span class="block font-medium text-ink-secondary">选择初始模板</span>
            <div class="grid grid-cols-1 gap-2">
              <button
                v-for="tpl in templateOptions"
                :key="tpl.kind"
                type="button"
                class="group relative flex items-start gap-2.5 rounded-lg border p-3 text-left transition-colors cursor-pointer"
                :class="
                  templateKind === tpl.kind
                    ? 'border-pine bg-pine-soft/55 text-ink'
                    : 'border-border bg-canvas/80 text-ink-secondary hover:border-border-strong hover:bg-surface-hover'
                "
                @click="templateKind = tpl.kind"
              >
                <span
                  class="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md"
                  :class="
                    templateKind === tpl.kind
                      ? 'bg-pine text-white'
                      : 'bg-surface border border-border text-ink-muted'
                  "
                >
                  <SlidersHorizontal v-if="tpl.kind === 'current'" class="h-3.5 w-3.5" />
                  <Building2 v-else-if="tpl.kind === 'new_home'" class="h-3.5 w-3.5" />
                  <Home v-else class="h-3.5 w-3.5" />
                </span>

                <div class="min-w-0 flex-1 pr-5">
                  <div class="font-semibold text-ink text-xs leading-snug">
                    {{ tpl.title }}
                  </div>
                  <p class="mt-0.5 text-[11px] leading-relaxed text-ink-muted">
                    {{ tpl.desc }}
                  </p>
                </div>

                <span
                  v-if="templateKind === tpl.kind"
                  class="absolute right-2.5 top-2.5 flex h-4 w-4 items-center justify-center rounded-full bg-pine text-white"
                >
                  <Check class="h-2.5 w-2.5" />
                </span>
              </button>
            </div>
          </div>

          <!-- SaveAs hint pill -->
          <div
            v-else-if="mode === 'saveAs'"
            class="flex items-center gap-2 rounded-lg border border-border/80 bg-canvas px-3 py-2 text-[11px] text-ink-secondary"
          >
            <Copy class="h-3.5 w-3.5 shrink-0 text-pine" />
            <span>将以当前工作台里的参数与费用配置创建一个新的自建方案。</span>
          </div>

          <!-- Name input -->
          <label class="block space-y-1.5">
            <span class="flex items-center gap-1 font-medium text-ink-secondary">
              <span>方案名称</span>
              <span class="text-rust">*</span>
            </span>
            <input
              ref="nameInputEl"
              v-model="name"
              type="text"
              maxlength="48"
              required
              placeholder="例如：标准新房 · 精简装修方案"
              class="w-full rounded-lg border bg-canvas px-3 py-2 text-sm text-ink placeholder:text-ink-muted/70 focus:outline-none focus:border-pine transition-colors"
              :class="validationError ? 'border-rust' : 'border-border'"
              @input="validationError = null"
            />
            <p v-if="validationError" class="text-[11px] text-rust">
              {{ validationError }}
            </p>
          </label>

          <!-- Note textarea -->
          <label class="block space-y-1.5">
            <span class="block font-medium text-ink-secondary">
              备注说明 <span class="font-normal text-ink-muted">（选填）</span>
            </span>
            <textarea
              v-model="note"
              rows="2"
              maxlength="200"
              placeholder="记录假设前提，如小区、面积、家里支持范围或装修策略…"
              class="w-full resize-none rounded-lg border border-border bg-canvas px-3 py-2 text-xs text-ink placeholder:text-ink-muted/70 focus:outline-none focus:border-pine transition-colors"
            />
          </label>

          <!-- Server / submission error -->
          <div
            v-if="errorMessage"
            class="rounded-lg border border-rust/30 bg-rust-soft px-3 py-2 text-[11px] text-rust"
            role="alert"
          >
            {{ errorMessage }}
          </div>

          <!-- Footer actions -->
          <div class="flex items-center justify-end gap-2 pt-2 border-t border-border/80">
            <button
              type="button"
              class="rounded-lg border border-border bg-canvas px-3.5 py-2 text-xs font-medium text-ink-secondary hover:border-border-strong hover:text-ink transition-colors"
              :class="isSaving ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'"
              :disabled="isSaving"
              @click="requestClose"
            >
              取消
            </button>
            <button
              type="submit"
              class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-4 py-2 text-xs font-medium text-white hover:bg-pine-hover transition-colors disabled:opacity-50"
              :class="isSaving || !trimmedName ? 'cursor-not-allowed' : 'cursor-pointer'"
              :disabled="isSaving || !trimmedName"
            >
              <Loader2 v-if="isSaving" class="h-3.5 w-3.5 animate-spin" />
              <span>{{ isSaving ? '保存中…' : submitLabel }}</span>
            </button>
          </div>
        </form>
  </ModalDialog>
</template>
