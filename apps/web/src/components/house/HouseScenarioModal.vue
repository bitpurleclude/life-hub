<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { Building2, Check, Copy, Home, Loader2, SlidersHorizontal, X } from 'lucide-vue-next'
import type { ScenarioModalMode, ScenarioTemplateKind } from './types'

const props = withDefaults(
  defineProps<{
    open: boolean
    mode: ScenarioModalMode
    initialName?: string
    initialNote?: string
    isSaving?: boolean
    errorMessage?: string | null
  }>(),
  {
    initialName: '',
    initialNote: '',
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

const TEMPLATE_OPTIONS: readonly TemplateOption[] = [
  {
    kind: 'current',
    title: '基于当前参数',
    desc: '沿用此刻工作台里的价格 / 首付 / 费用项',
  },
  {
    kind: 'new_home',
    title: '新房毛坯模板',
    desc: '50万 · 20%首付 · 公积金直付 · 含契税/维修资金/装修/家具/应急金',
  },
  {
    kind: 'second_hand',
    title: '二手带装模板',
    desc: '55万 · 20%首付 · 20年 · 含契税/中介费/家具补充/应急金，不含维修资金与硬装',
  },
] as const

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

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && props.open && !props.isSaving) {
    event.preventDefault()
    emit('close')
  }
}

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
      window.addEventListener('keydown', onKeydown)
      await nextTick()
      nameInputEl.value?.focus()
      if (props.mode === 'edit' || props.mode === 'saveAs') {
        nameInputEl.value?.select()
      }
    } else {
      window.removeEventListener('keydown', onKeydown)
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="fixed inset-0 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      :aria-label="modalTitle"
    >
      <!-- Backdrop -->
      <div
        class="fixed inset-0 bg-ink/35 backdrop-blur-[1px] transition-opacity"
        @click="requestClose"
      />

      <!-- Dialog Card -->
      <div
        class="relative z-10 w-full max-w-[500px] rounded-xl border border-border bg-surface shadow-[var(--shadow-popover)] overflow-hidden"
      >
        <!-- Header -->
        <div class="flex items-start justify-between gap-3 border-b border-border px-5 py-4">
          <div class="min-w-0">
            <h2 class="text-base font-semibold text-ink leading-snug">
              {{ modalTitle }}
            </h2>
            <p class="mt-0.5 text-xs text-ink-muted">
              {{ modalSubtitle }}
            </p>
          </div>
          <button
            type="button"
            class="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-ink-secondary hover:bg-surface-muted transition-colors"
            :class="isSaving ? 'opacity-40 cursor-not-allowed' : 'cursor-pointer'"
            :disabled="isSaving"
            aria-label="关闭弹窗"
            @click="requestClose"
          >
            <X class="h-4 w-4" />
          </button>
        </div>

        <!-- Body -->
        <form class="p-5 space-y-4 text-xs" @submit.prevent="handleSubmit">
          <!-- Create mode template selector -->
          <div v-if="mode === 'create'" class="space-y-2">
            <span class="block font-medium text-ink-secondary">选择初始模板</span>
            <div class="grid grid-cols-1 gap-2">
              <button
                v-for="tpl in TEMPLATE_OPTIONS"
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
              placeholder="例如：50万新房 · 家里出装修"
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
      </div>
    </div>
  </Teleport>
</template>
