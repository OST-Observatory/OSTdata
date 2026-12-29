<template>
  <v-table v-if="rows.length" density="compact" class="filter-summary">
    <thead>
      <tr>
        <th scope="col">Filter</th>
        <!-- The card title says "Light frames per filter"; the short label keeps the table narrow -->
        <th scope="col" class="text-right">Frames</th>
        <th scope="col" class="text-right">Exposure</th>
        <th v-if="showNights" scope="col" class="text-right">Nights</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="row in rows" :key="row.filter || 'none'">
        <td>
          <FilterChip v-if="row.filter" :name="row.filter" size="small" />
          <span v-else class="text-medium-emphasis">no filter given</span>
        </td>
        <td class="text-right">{{ row.n_files }}</td>
        <td class="text-right">{{ formatDuration(row.exposure_s) }}</td>
        <td v-if="showNights" class="text-right">{{ row.n_nights }}</td>
      </tr>
    </tbody>
  </v-table>
  <div v-else class="text-medium-emphasis">No light frames with filter information</div>
</template>

<script setup>
import { computed } from 'vue'
import FilterChip from '@/components/ui/FilterChip.vue'
import { formatDuration } from '@/constants/classification'

/** Light frames per filter: [{filter, n_files, exposure_s, n_nights?}] from the API (filters / filter_summary). */
const props = defineProps({
  summary: { type: Array, default: () => [] },
  showNights: { type: Boolean, default: false },
})

const rows = computed(() => (Array.isArray(props.summary) ? props.summary : []))
</script>

<style scoped>
/* Narrow cells so all four columns fit narrow cards and phones without horizontal scrolling */
.filter-summary :deep(th),
.filter-summary :deep(td) {
  padding-inline: 8px !important;
  white-space: nowrap;
}
</style>
