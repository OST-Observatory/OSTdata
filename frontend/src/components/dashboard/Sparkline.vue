<template>
  <!-- Trend of a stat tile: monthly values as a thin line in the de-emphasis color, the current
       month as a dot in the chart accent; each point has a hover title, the whole has an aria-label -->
  <svg
    v-if="points.length > 1"
    class="sparkline"
    :viewBox="`0 0 ${WIDTH} ${HEIGHT}`"
    role="img"
    :aria-label="ariaLabel"
  >
    <path :d="linePath" class="sparkline__line" />
    <!-- Invisible hover targets, wider than the marks -->
    <rect
      v-for="p in points"
      :key="p.label"
      :x="Math.max(0, p.x - step / 2)"
      y="0"
      :width="step"
      :height="HEIGHT"
      class="sparkline__hit"
    >
      <title>{{ p.label }}: {{ format(p.value) }}</title>
    </rect>
    <circle :cx="last.x" :cy="last.y" r="4" class="sparkline__dot" :style="{ fill: accent }" />
  </svg>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  // [{ label: 'Mar 2026', value: 3 }, ...], oldest first
  series: { type: Array, required: true },
  accent: { type: String, required: true },
  // Spoken/hovered values, e.g. v => `${v} runs`
  format: { type: Function, default: (v) => String(v) },
  description: { type: String, default: 'Trend' },
})

const WIDTH = 120
const HEIGHT = 32
const PAD = 5 // room for the dot and its ring

const points = computed(() => {
  const s = props.series
  if (s.length < 2) return []
  const max = Math.max(...s.map(p => p.value), 0)
  const stepX = (WIDTH - 2 * PAD) / (s.length - 1)
  return s.map((p, i) => ({
    ...p,
    x: PAD + i * stepX,
    // Zero baseline at the bottom; an all-zero series stays a flat line on the baseline
    y: HEIGHT - PAD - (max > 0 ? (p.value / max) * (HEIGHT - 2 * PAD) : 0),
  }))
})
const step = computed(() => (points.value.length > 1 ? points.value[1].x - points.value[0].x : WIDTH))
const last = computed(() => points.value[points.value.length - 1])
const linePath = computed(() => points.value.map((p, i) => `${i ? 'L' : 'M'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' '))
const ariaLabel = computed(() => {
  const s = props.series
  if (!s.length) return props.description
  const peak = s.reduce((a, b) => (b.value > a.value ? b : a), s[0])
  return `${props.description}: ${s[0].label} to ${s[s.length - 1].label}; latest ${props.format(s[s.length - 1].value)}, peak ${props.format(peak.value)} in ${peak.label}`
})
</script>

<style scoped>
.sparkline {
  display: block;
  width: 120px;
  height: 32px;
  flex: 0 0 auto;
  overflow: visible;
}

.sparkline__line {
  fill: none;
  stroke: rgba(var(--v-theme-on-surface), 0.55);
  stroke-width: 2px;
  stroke-linejoin: round;
  stroke-linecap: round;
}

.sparkline__dot {
  stroke: rgb(var(--v-theme-surface));
  stroke-width: 2px;
}

.sparkline__hit {
  fill: transparent;
}
</style>
