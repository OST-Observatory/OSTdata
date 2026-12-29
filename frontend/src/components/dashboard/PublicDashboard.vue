<template>
  <section class="public-dashboard" aria-labelledby="dashboard-heading">
    <div class="d-flex align-baseline flex-wrap ga-2 mb-3">
      <h2 id="dashboard-heading" class="text-title-large">The archive at a glance</h2>
      <span v-if="stats?.generated_at" class="text-body-small text-medium-emphasis">
        Updated {{ formatDateTime(stats.generated_at, { dateStyle: 'medium', timeStyle: 'short' }) }}
      </span>
    </div>

    <v-alert v-if="error" type="error" variant="tonal" class="mb-4">
      Failed to load the archive statistics.
      <template #append>
        <v-btn size="small" variant="text" @click="load">Retry</v-btn>
      </template>
    </v-alert>

    <!-- Key figures -->
    <v-row density="compact" class="mb-2">
      <v-col v-for="tile in tiles" :key="tile.label" cols="12" sm="6" lg="3">
        <v-skeleton-loader v-if="loading" type="article" class="h-100" />
        <StatTile v-else-if="stats" v-bind="tile" />
      </v-col>
    </v-row>

    <!-- Observing activity -->
    <v-card variant="outlined" class="mb-4">
      <v-card-item>
        <v-card-title class="text-body-large font-weight-medium">Observing activity</v-card-title>
        <v-card-subtitle>Observation runs per month (by mid-observation date)</v-card-subtitle>
        <template #append>
          <v-btn-toggle v-model="activityView" density="compact" variant="outlined" divided mandatory>
            <v-btn value="chart" icon="mdi-chart-bar" aria-label="Show as chart" />
            <v-btn value="table" icon="mdi-table" aria-label="Show as table" />
          </v-btn-toggle>
        </template>
      </v-card-item>
      <v-card-text>
        <v-skeleton-loader v-if="loading" type="image" />
        <template v-else-if="monthly.length">
          <p class="text-body-medium text-medium-emphasis mb-3">
            {{ formatInteger(activitySummary.total) }} runs since {{ formatMonth(monthly[0].month) }}<template v-if="activitySummary.busiest">;
              busiest month: {{ formatMonth(activitySummary.busiest.month) }} ({{ formatInteger(activitySummary.busiest.count) }})</template>.
            <template v-if="activitySummary.last12 !== null">{{ formatInteger(activitySummary.last12) }} in the last 12 months.</template>
          </p>
          <MonthlyColumns
            v-if="activityView === 'chart'"
            :series="monthly"
            aria-label="Column chart of observation runs per month"
          />
          <div v-else class="activity-table-wrapper">
            <v-table density="compact" class="activity-table">
              <caption class="sr-only">Observation runs per month</caption>
              <thead>
                <tr>
                  <th scope="col">Year</th>
                  <th v-for="m in MONTH_NAMES" :key="m" scope="col" class="text-right">{{ m }}</th>
                  <th scope="col" class="text-right">Total</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in activityTable" :key="row.year">
                  <th scope="row">{{ row.year }}</th>
                  <td v-for="(c, i) in row.counts" :key="i" class="text-right">{{ c === null ? '' : c }}</td>
                  <td class="text-right font-weight-medium">{{ row.total }}</td>
                </tr>
              </tbody>
            </v-table>
          </div>
        </template>
        <div v-else-if="stats" class="text-body-medium text-medium-emphasis">No dated observation runs yet.</div>
      </v-card-text>
    </v-card>

    <v-row>
      <!-- Latest observations -->
      <v-col cols="12" lg="7">
        <v-card variant="outlined" class="h-100">
          <v-card-item>
            <v-card-title class="text-body-large font-weight-medium">Latest observations</v-card-title>
            <template #append>
              <v-btn variant="text" size="small" :to="{ path: '/observation-runs' }" append-icon="mdi-chevron-right">All runs</v-btn>
            </template>
          </v-card-item>
          <v-card-text>
            <v-skeleton-loader v-if="loading" type="list-item-two-line@4" />
            <ul v-else-if="stats?.latest_runs?.length" class="latest-runs">
              <li v-for="run in stats.latest_runs" :key="run.pk" class="latest-run">
                <div class="latest-run-date text-body-medium text-medium-emphasis">
                  {{ formatDateTime(jdToDate(run.mid_observation_jd), { dateStyle: 'medium' }) }}
                </div>
                <div class="latest-run-main">
                  <router-link :to="`/observation-runs/${run.pk}`" class="latest-run-name">{{ run.name }}</router-link>
                  <div class="d-flex flex-wrap ga-1 mt-1">
                    <v-chip
                      v-for="t in run.targets.slice(0, 4)"
                      :key="t.pk"
                      :to="`/objects/${t.pk}`"
                      size="x-small"
                      variant="outlined"
                      color="primary"
                    >{{ t.name }}</v-chip>
                    <span v-if="run.targets.length > 4" class="text-body-small text-medium-emphasis">+{{ run.targets.length - 4 }} more</span>
                  </div>
                </div>
                <div class="latest-run-meta text-body-small text-medium-emphasis">
                  <span v-if="run.n_light > 0">{{ formatInteger(run.n_light) }} {{ run.n_light === 1 ? 'light frame' : 'light frames' }}</span>
                  <span v-else>No light frames</span>
                  <span v-if="run.photometry" class="kind-tag">Photometry</span>
                  <span v-if="run.spectroscopy" class="kind-tag">Spectroscopy</span>
                </div>
              </li>
            </ul>
            <div v-else-if="stats" class="text-body-medium text-medium-emphasis">No observation runs yet.</div>
          </v-card-text>
        </v-card>
      </v-col>

      <!-- Most observed objects -->
      <v-col cols="12" lg="5">
        <v-card variant="outlined" class="h-100">
          <v-card-item>
            <v-card-title class="text-body-large font-weight-medium">Most observed objects</v-card-title>
            <v-card-subtitle>Number of observation runs</v-card-subtitle>
          </v-card-item>
          <v-card-text>
            <v-skeleton-loader v-if="loading" type="list-item@6" />
            <BarList
              v-else-if="topObjects.length"
              :items="topObjects"
              aria-label="Most observed objects by number of observation runs"
            />
            <div v-else-if="stats" class="text-body-medium text-medium-emphasis">No objects yet.</div>
          </v-card-text>
        </v-card>
      </v-col>

      <!-- Distributions -->
      <v-col cols="12" md="4">
        <v-card variant="outlined" class="h-100">
          <v-card-item>
            <v-card-title class="text-body-large font-weight-medium">Objects by type</v-card-title>
          </v-card-item>
          <v-card-text>
            <v-skeleton-loader v-if="loading" type="list-item@5" />
            <BarList v-else-if="stats" :items="objectsByType" hide-zero aria-label="Objects by type" />
          </v-card-text>
        </v-card>
      </v-col>
      <v-col cols="12" md="4">
        <v-card variant="outlined" class="h-100">
          <v-card-item>
            <v-card-title class="text-body-large font-weight-medium">Data files by exposure type</v-card-title>
          </v-card-item>
          <v-card-text>
            <v-skeleton-loader v-if="loading" type="list-item@5" />
            <BarList v-else-if="stats" :items="filesByType" :format-value="formatCount" hide-zero aria-label="Data files by exposure type" />
          </v-card-text>
        </v-card>
      </v-col>
      <v-col cols="12" md="4">
        <v-card variant="outlined" class="h-100">
          <v-card-item>
            <v-card-title class="text-body-large font-weight-medium">Data reduction status</v-card-title>
            <v-card-subtitle>Observation runs</v-card-subtitle>
          </v-card-item>
          <v-card-text>
            <v-skeleton-loader v-if="loading" type="list-item@4" />
            <BarList v-else-if="stats" :items="runsByStatus" aria-label="Observation runs by data reduction status" />
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>
  </section>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '@/services/api'
import { formatDateTime, jdToDate } from '@/utils/datetime'
import BarList from './BarList.vue'
import MonthlyColumns from './MonthlyColumns.vue'
import StatTile from './StatTile.vue'
import { useChartColors } from './chartColors'
import { formatBytes, formatCount, formatInteger, formatMonth } from './format'

const MONTH_NAMES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

const stats = ref(null)
const loading = ref(true)
const error = ref(false)
const activityView = ref('chart')

async function load() {
  loading.value = true
  error.value = false
  try {
    stats.value = await api.getDashboardStats()
  } catch (e) {
    console.error('Failed to load dashboard statistics', e)
    error.value = true
  } finally {
    loading.value = false
  }
}
onMounted(load)

const recentSub = (n) => {
  const days = stats.value?.recent_days || 30
  return n > 0 ? `+${formatInteger(n)} in the last ${days} days` : `None added in the last ${days} days`
}

// Stat tile trends: the last 12 months of the monthly series (by observation date)
const TREND_MONTHS = 12
const chartColors = useChartColors()
const trendProps = (field, format) => {
  const series = (stats.value?.runs_per_month || []).slice(-TREND_MONTHS)
  if (series.length < 2 || series[0][field] === undefined) return {}
  return {
    trend: series.map(p => ({ label: formatMonth(p.month), value: Number(p[field]) || 0 })),
    trendAccent: chartColors.bar.value,
    trendFormat: format,
  }
}

const tiles = computed(() => {
  const s = stats.value
  if (!s) return [{ label: 'runs' }, { label: 'objects' }, { label: 'files' }, { label: 'exposure' }]
  return [
    { label: 'Observation runs', icon: 'mdi-telescope', value: formatCount(s.totals.runs), sub: recentSub(s.recent.runs), to: '/observation-runs',
      ...trendProps('count', (v) => `${formatInteger(v)} ${v === 1 ? 'run' : 'runs'}`) },
    { label: 'Objects', icon: 'mdi-star-four-points-outline', value: formatCount(s.totals.objects), sub: recentSub(s.recent.objects), to: '/objects',
      ...trendProps('new_objects', (v) => `${formatInteger(v)} first observed`) },
    { label: 'Data files', icon: 'mdi-file-multiple-outline', value: formatCount(s.totals.files), sub: `${formatBytes(s.totals.storage_bytes)} archived`, to: '/datafiles',
      ...trendProps('files', (v) => `${formatInteger(v)} files`) },
    { label: 'Light exposure', icon: 'mdi-timer-outline', value: `${formatInteger(Math.round(s.totals.light_hours))} h`, sub: 'Total exposure time of light frames',
      ...trendProps('light_hours', (v) => `${v.toFixed(1)} h`) },
  ]
})

const monthly = computed(() => stats.value?.runs_per_month || [])

const activitySummary = computed(() => {
  const series = monthly.value
  let busiest = null
  let total = 0
  for (const p of series) {
    total += p.count
    if (p.count > 0 && (!busiest || p.count > busiest.count)) busiest = p
  }
  const last12 = series.length ? series.slice(-12).reduce((sum, p) => sum + p.count, 0) : null
  return { total, busiest, last12 }
})

// Table view of the chart: one row per year, newest first; months outside the series stay empty
const activityTable = computed(() => {
  const byYear = new Map()
  for (const p of monthly.value) {
    const year = p.month.slice(0, 4)
    if (!byYear.has(year)) byYear.set(year, Array(12).fill(null))
    byYear.get(year)[Number(p.month.slice(5)) - 1] = p.count
  }
  return [...byYear.entries()]
    .sort((a, b) => b[0].localeCompare(a[0]))
    .map(([year, counts]) => ({ year, counts, total: counts.reduce((s, c) => s + (c || 0), 0) }))
})

const topObjects = computed(() => (stats.value?.top_objects || []).map(o => ({
  key: o.pk, label: o.name, value: o.n_runs, to: `/objects/${o.pk}`,
})))

const objectsByType = computed(() => (stats.value?.objects_by_type || [])
  .map(r => ({ key: r.code, label: r.label, value: r.count, to: { path: '/objects', query: { type: r.code } } }))
  .sort((a, b) => b.value - a.value))

const filesByType = computed(() => (stats.value?.files_by_exposure_type || [])
  .map(r => ({ key: r.code, label: r.label, value: r.count, to: { path: '/datafiles', query: { effective_exposure_type: r.code } } }))
  .sort((a, b) => b.value - a.value))

const runsByStatus = computed(() => (stats.value?.runs_by_status || [])
  .map(r => ({ key: r.code, label: r.label, value: r.count, to: { path: '/observation-runs', query: { status: r.code } } })))
</script>

<style scoped>
.latest-runs {
  list-style: none;
  padding: 0;
  margin: 0;
}
.latest-run {
  display: grid;
  grid-template-columns: 7.5em 1fr auto;
  gap: 4px 16px;
  align-items: start;
  padding: 10px 0;
  border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.08);
}
.latest-run:last-child {
  border-bottom: none;
}
.latest-run-name {
  font-weight: 500;
  color: rgb(var(--v-theme-primary));
  text-decoration: none;
  word-break: break-word;
}
.latest-run-name:hover,
.latest-run-name:focus-visible {
  text-decoration: underline;
}
.latest-run-meta {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
  white-space: nowrap;
}
.kind-tag {
  border: 1px solid rgba(var(--v-theme-on-surface), 0.2);
  border-radius: 4px;
  padding: 0 6px;
}
@media (max-width: 600px) {
  .latest-run {
    grid-template-columns: 1fr auto;
  }
  .latest-run-date {
    grid-column: 1 / -1;
  }
}
.activity-table-wrapper {
  overflow-x: auto;
}
.activity-table :deep(td),
.activity-table :deep(th) {
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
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
