<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { AlertCircle, Compass, Eye, EyeOff, Loader2, Lock } from 'lucide-vue-next'
import { ApiRequestError, getErrorMessage } from '@/api'
import { sanitizeRedirectPath, useAuth } from '@/composables/useAuth'
import { queryClient } from '@/queryClient'

const route = useRoute()
const router = useRouter()
const { signIn } = useAuth()

const username = ref('admin')
const password = ref('')
const showPassword = ref(false)
const submitting = ref(false)
const errorMessage = ref('')
const passwordInputRef = ref<HTMLInputElement | null>(null)

const canSubmit = computed(() => username.value.trim().length > 0 && password.value.length > 0)

function formatLoginError(err: unknown): string {
  const base = getErrorMessage(err, '登录失败，请稍后重试')
  if (err instanceof ApiRequestError && err.status === 429) {
    const details = err.details as { retryAfterSeconds?: unknown } | undefined
    const retryAfter =
      typeof details?.retryAfterSeconds === 'number' && details.retryAfterSeconds > 0
        ? Math.ceil(details.retryAfterSeconds)
        : null
    if (retryAfter && !/[秒分]/.test(base)) {
      return `${base}（请 ${retryAfter} 秒后再试）`
    }
  }
  return base
}

async function handleSubmit() {
  if (submitting.value || !canSubmit.value) return
  errorMessage.value = ''
  submitting.value = true
  try {
    await signIn(username.value, password.value)
    queryClient.clear()
    const target = sanitizeRedirectPath(route.query.redirect)
    await router.replace(target)
  } catch (err) {
    errorMessage.value = formatLoginError(err)
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  passwordInputRef.value?.focus()
})
</script>

<template>
  <div class="min-h-dvh bg-canvas text-ink flex flex-col items-center justify-center px-4 py-10">
    <div class="w-full max-w-[396px]">
      <!-- 品牌头 -->
      <div class="flex flex-col items-center text-center mb-6">
        <div class="h-11 w-11 rounded-xl bg-pine text-surface flex items-center justify-center shadow-[var(--shadow-card)]">
          <Compass class="h-5 w-5" :stroke-width="2" />
        </div>
        <h1 class="font-editorial text-2xl font-semibold tracking-tight text-ink mt-3 leading-tight">
          life-hub
        </h1>
        <p class="text-xs text-ink-muted mt-1">私人事务与财务手账</p>
      </div>

      <!-- 登录卡片 -->
      <section class="rounded-xl border border-border bg-surface p-5 sm:p-6 shadow-[var(--shadow-card)]">
        <div class="mb-5">
          <h2 class="text-[15px] font-semibold text-ink leading-snug">验证访问身份</h2>
          <p class="text-xs text-ink-muted mt-1">
            请输入账号与密码以访问您的个人财务与决策数据
          </p>
        </div>

        <form class="space-y-4" @submit.prevent="handleSubmit">
          <div
            v-if="errorMessage"
            role="alert"
            class="rounded-lg border border-rust/25 bg-rust-soft px-3.5 py-2.5 text-xs text-rust flex items-start gap-2 leading-relaxed"
          >
            <AlertCircle class="h-4 w-4 shrink-0 mt-0.5" :stroke-width="1.75" />
            <span class="num">{{ errorMessage }}</span>
          </div>

          <div class="space-y-1.5">
            <label for="login-username" class="block text-xs font-medium text-ink-secondary">
              用户名
            </label>
            <input
              id="login-username"
              v-model="username"
              type="text"
              autocomplete="username"
              spellcheck="false"
              required
              :disabled="submitting"
              placeholder="请输入用户名"
              class="w-full h-10 rounded-lg border border-border-strong bg-surface px-3 text-sm text-ink placeholder:text-ink-muted focus:outline-none focus:border-pine focus:ring-2 focus:ring-pine/15 disabled:bg-surface-muted disabled:text-ink-muted transition-colors duration-150"
            />
          </div>

          <div class="space-y-1.5">
            <label for="login-password" class="block text-xs font-medium text-ink-secondary">
              密码
            </label>
            <div class="relative">
              <input
                id="login-password"
                ref="passwordInputRef"
                v-model="password"
                :type="showPassword ? 'text' : 'password'"
                autocomplete="current-password"
                required
                :disabled="submitting"
                placeholder="请输入登录密码"
                class="w-full h-10 rounded-lg border border-border-strong bg-surface pl-3 pr-10 text-sm text-ink placeholder:text-ink-muted focus:outline-none focus:border-pine focus:ring-2 focus:ring-pine/15 disabled:bg-surface-muted disabled:text-ink-muted transition-colors duration-150"
              />
              <button
                type="button"
                :disabled="submitting"
                :aria-label="showPassword ? '隐藏密码' : '显示密码'"
                class="absolute right-1.5 top-1/2 -translate-y-1/2 h-7 w-7 rounded-md flex items-center justify-center text-ink-muted hover:text-ink hover:bg-surface-muted disabled:opacity-50 transition-colors duration-150 cursor-pointer"
                @click="showPassword = !showPassword"
              >
                <EyeOff v-if="showPassword" class="h-4 w-4" :stroke-width="1.75" />
                <Eye v-else class="h-4 w-4" :stroke-width="1.75" />
              </button>
            </div>
          </div>

          <button
            type="submit"
            :disabled="submitting || !canSubmit"
            class="w-full h-10 mt-1 rounded-lg bg-pine text-surface text-sm font-medium hover:bg-pine-hover disabled:opacity-55 disabled:cursor-not-allowed transition-colors duration-150 inline-flex items-center justify-center gap-2 cursor-pointer"
          >
            <Loader2 v-if="submitting" class="h-4 w-4 animate-spin" :stroke-width="2" />
            <span>{{ submitting ? '登录中…' : '登录' }}</span>
          </button>
        </form>
      </section>

      <div class="mt-5 flex items-center justify-center gap-1.5 text-[11px] text-ink-muted">
        <Lock class="h-3 w-3 shrink-0" :stroke-width="1.75" />
        <span>仅限个人私密访问 · 会话凭据由 HttpOnly Cookie 保护</span>
      </div>
    </div>
  </div>
</template>
