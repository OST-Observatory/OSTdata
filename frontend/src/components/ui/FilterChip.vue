<template>
  <v-chip v-if="name" :color="filterColor(name)" :size="size" class="filter-chip">
    {{ name }}<template v-if="count != null">&nbsp;<span class="filter-count">×{{ count }}</span></template>
    <v-tooltip v-if="tooltip" activator="parent" location="top">{{ tooltip }}</v-tooltip>
  </v-chip>
  <span v-else class="text-medium-emphasis">–</span>
</template>

<script setup>
import { computed } from 'vue'
import { filterColor } from '@/constants/classification'

/**
 * Photometric filter of a file or run: the canonical name (filter_normalized) with a fixed color; the
 * FILTER value of the header in the tooltip when written differently (e.g. 'H alpha' for Ha).
 */
const props = defineProps({
  name: { type: String, default: '' },
  raw: { type: String, default: '' },
  count: { type: Number, default: null },
  size: { type: String, default: 'x-small' },
  // Additional tooltip text, e.g. '40 light frames, 1.2 h'
  detail: { type: String, default: '' },
})

const tooltip = computed(() => {
  const raw = (props.raw || '').trim()
  return [raw && raw !== props.name ? `Header: ${raw}` : '', props.detail].filter(Boolean).join(' · ')
})
</script>

<style scoped>
.filter-count {
  opacity: 0.8;
}
</style>
