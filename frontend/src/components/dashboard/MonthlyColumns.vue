<template>
  <div ref="container" class="monthly-columns">
    <svg
      v-if="width > 0 && series.length"
      :width="width"
      :height="height"
      :viewBox="`0 0 ${width} ${height}`"
      class="chart-svg"
      tabindex="0"
      role="group"
      :aria-label="`${ariaLabel}. Use the left and right arrow keys to read the months.`"
      @pointermove="onPointerMove"
      @pointerleave="active = null"
      @keydown="onKeydown"
      @blur="active = null"
    >
      <!-- Gridlines and y ticks -->
      <g class="grid" aria-hidden="true">
        <g v-for="tick in yTicks" :key="`y-${tick}`">
          <line :x1="margin.left" :x2="width - margin.right" :y1="yScale(tick)" :y2="yScale(tick)" class="grid-line" />
          <text :x="margin.left - 8" :y="yScale(tick)" class="axis-text" text-anchor="end" dominant-baseline="middle">
            {{ formatInteger(tick) }}
          </text>
        </g>
      </g>

      <!-- Columns -->
      <g aria-hidden="true">
        <path
          v-for="(col, i) in columns"
          :key="col.month"
          :d="col.path"
          :fill="colors.bar.value"
          :opacity="active === null || active === i ? 1 : 0.45"
        />
      </g>

      <!-- Direct label on the busiest month only -->
      <text
        v-if="maxIndex !== null && active === null"
        :x="columns[maxIndex].cx"
        :y="columns[maxIndex].top - 6"
        class="value-text"
        text-anchor="middle"
        aria-hidden="true"
      >
        {{ formatInteger(series[maxIndex].count) }}
      </text>

      <!-- X axis labels -->
      <g aria-hidden="true">
        <text
          v-for="label in xLabels"
          :key="`x-${label.month}`"
          :x="label.x"
          :y="height - 6"
          class="axis-text"
          text-anchor="middle"
        >
          {{ label.text }}
        </text>
      </g>

      <!-- Hairline through the active month -->
      <line
        v-if="active !== null"
        :x1="columns[active].cx"
        :x2="columns[active].cx"
        :y1="margin.top"
        :y2="height - margin.bottom"
        class="hover-line"
        aria-hidden="true"
      />
    </svg>

    <div
      v-if="active !== null && tooltip"
      class="chart-tooltip"
      :style="{ left: `${tooltip.left}px`, top: `${tooltip.top}px` }"
      aria-hidden="true"
    >
      <div class="tooltip-value">{{ formatInteger(tooltip.count) }} {{ tooltip.count === 1 ? unit : unitPlural }}</div>
      <div class="tooltip-label">{{ tooltip.label }}</div>
    </div>
    <!-- Screen reader readout of the keyboard selection -->
    <div class="sr-only" aria-live="polite">
      <span v-if="active !== null && tooltip">{{ tooltip.label }}: {{ tooltip.count }} {{ tooltip.count === 1 ? unit : unitPlural }}</span>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useChartColors } from './chartColors'
import { formatInteger, formatMonth, formatShortMonth } from './format'

const props = defineProps({
  // [{ month: 'YYYY-MM', count }]
  series: { type: Array, required: true },
  ariaLabel: { type: String, required: true },
  unit: { type: String, default: 'run' },
  unitPlural: { type: String, default: 'runs' },
  height: { type: Number, default: 240 },
})

const colors = useChartColors()
const container = ref(null)
const width = ref(0)
const active = ref(null)
const margin = { top: 22, right: 8, bottom: 26, left: 40 }

let observer = null
onMounted(() => {
  observer = new ResizeObserver(entries => {
    width.value = Math.floor(entries[0].contentRect.width)
  })
  if (container.value) observer.observe(container.value)
})
onBeforeUnmount(() => observer?.disconnect())

const plotWidth = computed(() => Math.max(0, width.value - margin.left - margin.right))
const plotHeight = computed(() => props.height - margin.top - margin.bottom)

// Clean y ticks: steps of 1, 2 or 5 x 10^k, at most ~4 intervals
const yTicks = computed(() => {
  const max = Math.max(1, ...props.series.map(p => p.count))
  const raw = max / 4
  const pow = Math.pow(10, Math.floor(Math.log10(raw)))
  const step = Math.max(1, [1, 2, 5, 10].map(m => m * pow).find(s => s >= raw))
  const ticks = []
  // Up to the first tick at or above the maximum
  for (let t = 0; t < max + step; t += step) {
    ticks.push(t)
    if (t >= max) break
  }
  return ticks
})
const yMax = computed(() => yTicks.value[yTicks.value.length - 1] || 1)
const yScale = (v) => margin.top + plotHeight.value * (1 - v / yMax.value)

const slot = computed(() => (props.series.length ? plotWidth.value / props.series.length : 0))

const columns = computed(() => {
  const barWidth = Math.max(1, Math.min(24, slot.value - 2))
  const baseline = yScale(0)
  return props.series.map((p, i) => {
    const cx = margin.left + slot.value * (i + 0.5)
    const x = cx - barWidth / 2
    const top = yScale(p.count)
    const h = baseline - top
    let path = ''
    if (p.count > 0) {
      // Rounded data end (top), square at the baseline
      const r = Math.min(4, barWidth / 2, h)
      path = `M${x},${baseline} V${top + r} Q${x},${top} ${x + r},${top} H${x + barWidth - r} Q${x + barWidth},${top} ${x + barWidth},${top + r} V${baseline} Z`
    }
    return { month: p.month, cx, top, path }
  })
})

const maxIndex = computed(() => {
  let best = null
  props.series.forEach((p, i) => {
    if (p.count > 0 && (best === null || p.count > props.series[best].count)) best = i
  })
  return best
})

// X labels: every month for short ranges, otherwise January of every n-th year
const xLabels = computed(() => {
  const n = props.series.length
  if (!n) return []
  const minSpacing = 44
  const out = []
  if (n <= 18 && slot.value * 3 >= minSpacing) {
    const every = slot.value >= minSpacing ? 1 : 3
    props.series.forEach((p, i) => {
      if (i % every === 0) {
        const m = p.month.slice(5) === '01' || i === 0 ? `${formatShortMonth(p.month)} ${p.month.slice(2, 4)}` : formatShortMonth(p.month)
        out.push({ month: p.month, x: columns.value[i].cx, text: m })
      }
    })
    return out
  }
  const yearSlots = slot.value * 12
  const everyYears = Math.max(1, Math.ceil(minSpacing / Math.max(yearSlots, 1)))
  props.series.forEach((p, i) => {
    const year = Number(p.month.slice(0, 4))
    if (p.month.slice(5) === '01' && year % everyYears === 0) {
      out.push({ month: p.month, x: columns.value[i].cx, text: String(year) })
    }
  })
  if (!out.length) out.push({ month: props.series[0].month, x: columns.value[0].cx, text: props.series[0].month.slice(0, 4) })
  return out
})

const tooltip = computed(() => {
  if (active.value === null) return null
  const p = props.series[active.value]
  const col = columns.value[active.value]
  if (!p || !col) return null
  const left = Math.min(Math.max(col.cx, 70), width.value - 70)
  return { count: p.count, label: formatMonth(p.month), left, top: Math.max(0, Math.min(col.top, yScale(0)) - 8) }
})

function onPointerMove(event) {
  const rect = event.currentTarget.getBoundingClientRect()
  const x = event.clientX - rect.left - margin.left
  if (x < 0 || x > plotWidth.value || !slot.value) {
    active.value = null
    return
  }
  active.value = Math.min(props.series.length - 1, Math.max(0, Math.floor(x / slot.value)))
}

function onKeydown(event) {
  const last = props.series.length - 1
  const current = active.value
  let next = null
  // Without a selection both arrows start at the latest month
  if (event.key === 'ArrowLeft') next = current === null ? last : Math.max(0, current - 1)
  else if (event.key === 'ArrowRight') next = current === null ? last : Math.min(last, current + 1)
  else if (event.key === 'Home') next = 0
  else if (event.key === 'End') next = last
  else if (event.key === 'Escape') { active.value = null; return }
  if (next !== null) {
    event.preventDefault()
    active.value = next
  }
}
</script>

<style scoped>
.monthly-columns {
  position: relative;
  width: 100%;
}
.chart-svg {
  display: block;
  overflow: visible;
}
.chart-svg:focus-visible {
  outline: 2px solid rgb(var(--v-theme-primary));
  outline-offset: 4px;
  border-radius: 4px;
}
.grid-line {
  stroke: rgba(var(--v-theme-on-surface), 0.12);
  stroke-width: 1;
  shape-rendering: crispEdges;
}
.hover-line {
  stroke: rgba(var(--v-theme-on-surface), 0.35);
  stroke-width: 1;
  shape-rendering: crispEdges;
}
.axis-text {
  font-size: 11px;
  fill: rgba(var(--v-theme-on-surface), var(--v-medium-emphasis-opacity));
  font-variant-numeric: tabular-nums;
}
.value-text {
  font-size: 12px;
  font-weight: 600;
  fill: rgb(var(--v-theme-on-surface));
}
.chart-tooltip {
  position: absolute;
  transform: translate(-50%, -100%);
  pointer-events: none;
  background: rgb(var(--v-theme-surface));
  border: 1px solid rgba(var(--v-theme-on-surface), 0.16);
  border-radius: 6px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15);
  padding: 6px 10px;
  white-space: nowrap;
  z-index: 2;
}
.tooltip-value {
  font-weight: 600;
  color: rgb(var(--v-theme-on-surface));
}
.tooltip-label {
  font-size: 12px;
  color: rgba(var(--v-theme-on-surface), var(--v-medium-emphasis-opacity));
}
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}
</style>
