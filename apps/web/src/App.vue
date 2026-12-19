<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import AppShell from '@/components/layout/AppShell.vue'
import ConfirmDialogHost from '@/framework/components/ConfirmDialogHost.vue'

const route = useRoute()
const isRouteReady = computed(() => route.matched.length > 0)
const hideShell = computed(() => Boolean(route.meta.hideShell))
</script>

<template>
  <template v-if="isRouteReady">
    <RouterView v-if="hideShell" />
    <AppShell v-else>
      <RouterView />
    </AppShell>
  </template>
  <div v-else class="min-h-dvh bg-canvas" />
  <ConfirmDialogHost />
</template>
