import { computed } from 'vue'
import { useMutation, useQuery, useQueryClient, type QueryKey } from '@tanstack/vue-query'
import { getErrorMessage } from '@/api'
import { useConfirm, type ConfirmOptions } from '@/composables/useConfirm'
import { useNotice } from '@/composables/useNotice'

export interface WorkspaceCrudMessages {
  saveProfileSuccess?: string
  saveProfileError?: string
  createEntrySuccess?: string
  createEntryError?: string
  updateEntrySuccess?: string
  updateEntryError?: string
  deleteEntrySuccess?: string
  deleteEntryError?: string
  resetSuccess?: string
  resetError?: string
}

export interface UseWorkspaceCrudOptions<TWorkspace, TProfileIn, TEntryIn> {
  queryKey: QueryKey
  fetchWorkspace: (signal?: AbortSignal) => Promise<TWorkspace>
  saveProfile: (payload: TProfileIn) => Promise<TWorkspace>
  createEntry: (body: TEntryIn) => Promise<TWorkspace>
  updateEntry: (entryId: string, body: TEntryIn) => Promise<TWorkspace>
  deleteEntry: (entryId: string) => Promise<TWorkspace>
  resetWorkspace: () => Promise<TWorkspace>
  resetConfirm: ConfirmOptions
  messages?: WorkspaceCrudMessages
}

/**
 * 通用工作台（Profile + 多类 Entry + Reset）CRUD 组合函数。
 *
 * 统一封装：
 * - `useQuery` 读取与缓存键管理
 * - 5 组变更（`saveProfile` / `createEntry` / `updateEntry` / `deleteEntry` / `reset`）
 * - 成功后通过 `queryClient.setQueryData` 原地回写工作台快照并弹出 `useNotice` 提示
 * - 失败后统一经 `getErrorMessage` 弹出错误提示
 * - `useConfirm` 二次确认重置模板与聚合 `isBusy` 状态
 */
export function useWorkspaceCrud<TWorkspace, TProfileIn, TEntryIn>(
  options: UseWorkspaceCrudOptions<TWorkspace, TProfileIn, TEntryIn>,
) {
  const queryClient = useQueryClient()
  const { notice, showNotice, dismissNotice } = useNotice()
  const { confirm } = useConfirm()

  const query = useQuery({
    queryKey: options.queryKey,
    queryFn: ({ signal }) => options.fetchWorkspace(signal),
  })

  function applyWorkspace(next: TWorkspace, overrideMsg: string | null | undefined, fallbackMsg?: string) {
    queryClient.setQueryData<TWorkspace>(options.queryKey, next)
    const text = overrideMsg !== undefined ? overrideMsg : fallbackMsg
    if (text) {
      showNotice('pine', text)
    }
  }

  const saveProfileMutation = useMutation({
    mutationFn: (vars: { payload: TProfileIn; successMsg?: string | null }) =>
      options.saveProfile(vars.payload),
    onSuccess: (next, vars) => {
      applyWorkspace(next, vars.successMsg, options.messages?.saveProfileSuccess)
    },
    onError: (err) => {
      showNotice('rust', getErrorMessage(err, options.messages?.saveProfileError))
    },
  })

  const createEntryMutation = useMutation({
    mutationFn: (vars: { body: TEntryIn; successMsg?: string | null }) =>
      options.createEntry(vars.body),
    onSuccess: (next, vars) => {
      applyWorkspace(next, vars.successMsg, options.messages?.createEntrySuccess)
    },
    onError: (err) => {
      showNotice('rust', getErrorMessage(err, options.messages?.createEntryError))
    },
  })

  const updateEntryMutation = useMutation({
    mutationFn: (vars: { entryId: string; body: TEntryIn; successMsg?: string | null }) =>
      options.updateEntry(vars.entryId, vars.body),
    onSuccess: (next, vars) => {
      applyWorkspace(next, vars.successMsg, options.messages?.updateEntrySuccess)
    },
    onError: (err) => {
      showNotice('rust', getErrorMessage(err, options.messages?.updateEntryError))
    },
  })

  const deleteEntryMutation = useMutation({
    mutationFn: (vars: { entryId: string; successMsg?: string | null }) =>
      options.deleteEntry(vars.entryId),
    onSuccess: (next, vars) => {
      applyWorkspace(next, vars.successMsg, options.messages?.deleteEntrySuccess)
    },
    onError: (err) => {
      showNotice('rust', getErrorMessage(err, options.messages?.deleteEntryError))
    },
  })

  const resetMutation = useMutation({
    mutationFn: () => options.resetWorkspace(),
    onSuccess: (next) => {
      applyWorkspace(next, undefined, options.messages?.resetSuccess)
    },
    onError: (err) => {
      showNotice('rust', getErrorMessage(err, options.messages?.resetError))
    },
  })

  const isBusy = computed(
    () =>
      saveProfileMutation.isPending.value ||
      createEntryMutation.isPending.value ||
      updateEntryMutation.isPending.value ||
      deleteEntryMutation.isPending.value ||
      resetMutation.isPending.value,
  )

  function saveProfile(payload: TProfileIn, successMsg?: string | null) {
    saveProfileMutation.mutate({ payload, successMsg })
  }

  function createEntry(body: TEntryIn, successMsg?: string | null) {
    createEntryMutation.mutate({ body, successMsg })
  }

  function updateEntry(entryId: string, body: TEntryIn, successMsg?: string | null) {
    updateEntryMutation.mutate({ entryId, body, successMsg })
  }

  function deleteEntry(entryId: string, successMsg?: string | null) {
    deleteEntryMutation.mutate({ entryId, successMsg })
  }

  async function reset(): Promise<boolean> {
    const ok = await confirm(options.resetConfirm)
    if (!ok) return false
    resetMutation.mutate()
    return true
  }

  return {
    data: query.data,
    isLoading: query.isLoading,
    isPending: query.isPending,
    error: query.error,
    refetch: query.refetch,
    notice,
    showNotice,
    dismissNotice,
    isBusy,
    saveProfile,
    createEntry,
    updateEntry,
    deleteEntry,
    reset,
    saveProfileMutation,
    createEntryMutation,
    updateEntryMutation,
    deleteEntryMutation,
    resetMutation,
  }
}
