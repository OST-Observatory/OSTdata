<template>
  <!-- Horizontal bars, one series: every value is printed at its bar, so the list doubles as its own table -->
  <ul class="bar-list" :aria-label="ariaLabel">
    <li v-for="item in rows" :key="item.key">
      <component
        :is="item.to ? 'router-link' : 'div'"
        :to="item.to || undefined"
        class="bar-row"
        :class="{ 'bar-row-link': !!item.to }"
        :aria-label="`${item.label}: ${formatValue(item.value)}`"
      >
        <span class="bar-label text-body-medium" :title="item.label">{{ item.label }}</span>
        <span class="bar-track" aria-hidden="true">
          <span
            v-if="item.value > 0"
            class="bar-fill"
            :style="{ width: `max(4px, ${(item.value / max) * 100}%)`, backgroundColor: colors.bar.value }"
          />
        </span>
        <span class="bar-value text-body-medium">{{ formatValue(item.value) }}</span>
      </component>
    </li>
  </ul>
</template>

<script setup>
import { computed } from 'vue'
import { useChartColors } from './chartColors'
import { formatInteger } from './format'

const props = defineProps({
  // [{ key, label, value, to? }]
  items: { type: Array, required: true },
  ariaLabel: { type: String, required: true },
  formatValue: { type: Function, default: formatInteger },
  hideZero: { type: Boolean, default: false },
})

const colors = useChartColors()
const rows = computed(() => props.items.filter(i => !props.hideZero || i.value > 0))
const max = computed(() => Math.max(1, ...rows.value.map(i => i.value || 0)))
</script>

<style scoped>
.bar-list {
  list-style: none;
  padding: 0;
  margin: 0;
}
.bar-row {
  display: grid;
  grid-template-columns: minmax(96px, 38%) 1fr auto;
  align-items: center;
  gap: 12px;
  padding: 6px 8px;
  border-radius: 6px;
  color: rgb(var(--v-theme-on-surface));
  text-decoration: none;
}
.bar-row-link {
  cursor: pointer;
}
.bar-row-link:hover,
.bar-row-link:focus-visible {
  background-color: rgba(var(--v-theme-on-surface), 0.06);
}
.bar-row-link:hover .bar-label,
.bar-row-link:focus-visible .bar-label {
  text-decoration: underline;
}
.bar-label {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.bar-track {
  display: block;
  height: 12px;
}
.bar-fill {
  display: block;
  height: 100%;
  /* Square at the baseline, rounded data end */
  border-radius: 0 4px 4px 0;
}
.bar-value {
  min-width: 3.5em;
  text-align: right;
  font-variant-numeric: tabular-nums;
  color: rgba(var(--v-theme-on-surface), var(--v-medium-emphasis-opacity));
}
</style>
