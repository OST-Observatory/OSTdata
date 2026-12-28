<template>
  <v-table v-if="rows.length" density="compact" class="frame-summary">
    <thead>
      <tr>
        <th scope="col">Type</th>
        <th scope="col" class="text-right">Files</th>
        <th scope="col">Exposure times</th>
        <th v-if="showFilters" scope="col">Filters</th>
        <th v-if="showBinning" scope="col">Binning</th>
        <th v-if="showCameras" scope="col">Camera</th>
        <th v-if="showTemperature" scope="col" class="text-right">Sensor</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="row in rows" :key="row.type">
        <td>
          <v-chip size="small" :color="exposureTypeColor(row.type)" variant="flat">{{ typeLabel(row.type) }}</v-chip>
        </td>
        <td class="text-right">{{ row.n_files }}</td>
        <td>
          <span v-if="row.exptimes?.length">{{ row.exptimes.map(formatSeconds).join(', ') }}</span>
          <span v-else class="text-medium-emphasis">—</span>
          <span v-if="row.n_exptimes > (row.exptimes?.length || 0)" class="text-medium-emphasis">
            +{{ row.n_exptimes - row.exptimes.length }} more
          </span>
        </td>
        <td v-if="showFilters">
          <div v-if="row.filters?.length" class="d-flex flex-wrap ga-1">
            <FilterChip v-for="f in row.filters" :key="f" :name="f" />
          </div>
          <span v-else class="text-medium-emphasis">—</span>
        </td>
        <td v-if="showBinning">{{ row.binnings?.length ? row.binnings.join(', ') : '—' }}</td>
        <td v-if="showCameras">{{ row.cameras?.length ? row.cameras.join(', ') : '—' }}</td>
        <td v-if="showTemperature" class="text-right text-no-wrap">{{ formatTemperature(row.ccd_temp) }}</td>
      </tr>
    </tbody>
  </v-table>
  <div v-else class="text-medium-emphasis">No files</div>
</template>

<script setup>
import { computed } from 'vue'
import FilterChip from '@/components/ui/FilterChip.vue'
import { EXPOSURE_TYPE_ITEMS, exposureTypeColor } from '@/constants/classification'

/**
 * Files of a run per effective exposure type (overview.frames of the run detail API):
 * [{type, n_files, exposure_s, exptimes, n_exptimes, filters, binnings, cameras, ccd_temp}].
 * Columns without any information in the run are left out (e.g. binning when all files are 1x1).
 */
const props = defineProps({
  frames: { type: Array, default: () => [] },
})

const rows = computed(() => (Array.isArray(props.frames) ? props.frames : []))
const showFilters = computed(() => rows.value.some(r => r.filters?.length))
const showBinning = computed(() => rows.value.some(r => r.binnings?.some(b => b !== '1x1')))
// Camera per type only when the run used more than one
const showCameras = computed(() => new Set(rows.value.flatMap(r => r.cameras || [])).size > 1)
const showTemperature = computed(() => rows.value.some(r => r.ccd_temp))

const typeLabel = (code) => EXPOSURE_TYPE_ITEMS.find(i => i.value === code)?.label || code

const formatSeconds = (s) => {
  if (s >= 120) return `${+(s / 60).toFixed(1)} min`
  if (s < 0.1) return `${+(s * 1000).toPrecision(3)} ms` // bias frames, e.g. 0.125 ms
  return `${+Number(s).toFixed(s < 1 ? 3 : 1)} s`
}

const formatTemperature = (t) => {
  if (!t) return '—'
  const f = (v) => `${Math.round(v)}`.replace('-', '−')
  return Math.round(t.min) === Math.round(t.max) ? `${f(t.min)} °C` : `${f(t.min)} … ${f(t.max)} °C`
}
</script>
