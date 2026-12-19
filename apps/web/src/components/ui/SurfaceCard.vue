<script setup lang="ts">
withDefaults(
  defineProps<{
    padded?: boolean
  }>(),
  {
    padded: true,
  },
)
</script>

<template>
  <section
    class="min-w-0 rounded-xl border border-border bg-surface shadow-[var(--shadow-card)]"
    :class="padded ? 'p-4 sm:p-5' : 'overflow-hidden'"
  >
    <slot />
  </section>
</template>
