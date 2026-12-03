<template>
  <v-table v-if="rows.length" density="compact" class="spectra-summary">
    <thead>
      <tr>
        <th scope="col">Spectrograph</th>
        <th scope="col">Camera</th>
        <th scope="col" class="text-right">Spectra</th>
        <th scope="col" class="text-right">Exposure</th>
        <th v-if="showNights" scope="col" class="text-right">Nights</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="row in rows" :key="`${row.spectrograph}-${row.instrument}`">
        <td>
          <v-chip size="small" :color="spectrographColor(row.spectrograph)">{{ spectrographLabel(row.spectrograph) }}</v-chip>
        </td>
        <td>
          <v-chip v-if="row.instrument" size="small" :color="cameraColor(row.instrument)">{{ row.instrument }}</v-chip>
          <span v-else class="text-medium-emphasis">unknown</span>
        </td>
        <td class="text-right">{{ row.n_files }}</td>
        <td class="text-right">{{ formatDuration(row.exposure_s) }}</td>
        <td v-if="showNights" class="text-right">{{ row.n_nights }}</td>
      </tr>
    </tbody>
  </v-table>
  <div v-else class="text-medium-emphasis">No spectra</div>
</template>

<script setup>
import { computed } from 'vue'
import { cameraColor, formatDuration, spectrographColor, spectrographLabel } from '@/constants/classification'

/** Spectra per spectrograph and camera: [{spectrograph, instrument, n_files, exposure_s, n_nights}] (spectra_summary). */
const props = defineProps({
  summary: { type: Array, default: () => [] },
  // Off for a single observation run (always one night)
  showNights: { type: Boolean, default: true },
})

const rows = computed(() => (Array.isArray(props.summary) ? props.summary : []))
</script>
