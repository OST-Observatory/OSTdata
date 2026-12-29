<template>
  <!-- Skeleton placeholder while data loads; in tables only rows (the table already has its header) -->
  <div class="loading-state" aria-busy="true" aria-live="polite">
    <span class="sr-only">Loading…</span>
    <v-skeleton-loader :type="skeletonType" />
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  type: { type: String, default: 'table' },
})

const skeletonType = computed(() => (props.type === 'table' ? 'table-row-divider@6' : props.type))
</script>

<style scoped>
.loading-state {
  padding: 4px 0;
}

.loading-state :deep(.v-skeleton-loader) {
  background: transparent;
}
</style>
