<template>
  <v-container fluid class="home">
    <!-- Search first: most visitors look for an object -->
    <section class="home-hero mb-8" aria-labelledby="home-heading">
      <StarField />
      <h1 id="home-heading" class="text-headline-large mb-2">Overwhelmingly Small Telescope Data Archive</h1>
      <p class="text-body-large text-medium-emphasis mb-4 home-intro">
        Explore the observations made with the telescopes of the Overwhelmingly Small Telescope (OST) Observatory at the University of Potsdam. Search by object name, alias, or sky coordinates to quickly jump into details.
      </p>
      <form class="home-search" role="search" @submit.prevent="doSearch">
        <v-text-field
          v-model="query"
          class="home-search-field"
          variant="outlined"
          density="comfortable"
          hide-details
          clearable
          prepend-inner-icon="mdi-magnify"
          bg-color="surface"
          :loading="searching"
          label="Object name, alias or coordinates"
          placeholder="e.g. M67 • NGC 7000 • 10:45:03 +12:34:56 60&quot;"
          aria-describedby="home-search-help"
          @click:clear="clearSearch"
        />
        <v-btn type="submit" color="primary" variant="flat" size="large" :loading="searching" class="home-search-btn">
          Search
        </v-btn>
      </form>
      <div id="home-search-help" class="d-flex flex-wrap align-center ga-2 mt-2 text-body-small text-medium-emphasis">
        <span>Coordinates: RA hh:mm:ss, Dec ±dd:mm:ss, optional radius (60", 2', 0.1 deg). Try:</span>
        <v-chip v-for="ex in searchExamples" :key="ex" size="small" variant="outlined" @click="runExample(ex)">{{ ex }}</v-chip>
      </div>
    </section>

    <v-alert v-if="error" type="error" variant="tonal" class="mb-4">{{ error }}</v-alert>

    <v-row v-if="hasSearched && (objects.length || runs.length)">
      <v-col cols="12">
        <v-card class="mb-4">
          <v-card-title class="d-flex justify-space-between align-center">
            Objects ({{ objects.length }})
          </v-card-title>
          <v-card-text class="px-0">
            <v-skeleton-loader v-if="searching" type="table" />
            <v-data-table
              v-else
              :headers="objectHeaders"
              :items="objects"
              :items-per-page="10"
              class="custom-table"
            >
              <template #item.name="{ item }">
                <div>
                  <router-link :to="`/objects/${item.pk}`" class="text-decoration-none text-primary table-link cell-truncate">
                    {{ item.name }}
                  </router-link>
                  <div v-if="item.search_match_via" class="text-body-small text-medium-emphasis">
                    via alias {{ item.search_match_via }}
                  </div>
                </div>
              </template>
              <template #item.object_type="{ item }">{{ item.object_type_display }}</template>
              <template #item.ra="{ item }">{{ formatRA(item.ra) }}</template>
              <template #item.dec="{ item }">{{ formatDec(item.dec) }}</template>
              <template #item.photometry="{ item }">
                <v-icon :color="item.photometry ? 'success' : 'disabled'">{{ item.photometry ? 'mdi-check-circle' : 'mdi-close-circle' }}</v-icon>
              </template>
              <template #item.spectroscopy="{ item }">
                <v-icon :color="item.spectroscopy ? 'success' : 'disabled'">{{ item.spectroscopy ? 'mdi-check-circle' : 'mdi-close-circle' }}</v-icon>
              </template>
              <template #item.tags="{ item }">
                <div class="d-flex flex-wrap gap-1">
                  <TagChip v-for="tag in (item.tags || [])" :key="tag?.name || tag" :tag="tag" size="x-small" />
                </div>
              </template>
              <template #item.observation_runs="{ item }">
                <div class="d-flex flex-wrap gap-1">
                  <v-chip
                    v-for="run in (item.observation_run || [])"
                    :key="run.pk || run.id || run.name"
                    size="x-small"
                    variant="outlined"
                    color="primary"
                    class="mr-1"
                    :to="(run.pk || run.id) ? (`/observation-runs/${run.pk || run.id}`) : undefined"
                    link
                  >
                    {{ run.name }}
                  </v-chip>
                </div>
              </template>
              <template #no-data>
                <div class="text-secondary text-body-small">No objects found.</div>
              </template>
            </v-data-table>
          </v-card-text>
        </v-card>
      </v-col>
      <v-col cols="12" v-if="runs.length">
        <v-card class="mb-4">
          <v-card-title class="d-flex justify-space-between align-center">
            Observation Runs ({{ runs.length }})
          </v-card-title>
          <v-card-text class="px-0">
            <v-skeleton-loader v-if="searchingRuns" type="table" />
            <v-data-table
              v-else
              :headers="runHeaders"
              :items="runs"
              :items-per-page="10"
              class="custom-table"
            >
              <template #item.name="{ item }">
                <div>
                  <router-link :to="`/observation-runs/${item.pk || item.id}`" class="text-decoration-none text-primary table-link cell-truncate">
                    {{ item.name }}
                  </router-link>
                  <div v-if="item.search_match_via_aux" class="text-body-small text-medium-emphasis">
                    via auxiliary object {{ item.search_match_via_aux }}
                  </div>
                </div>
              </template>
              <template #item.date="{ item }">
                <template v-if="item.mid_observation_jd && item.mid_observation_jd > 0">
                  {{ formatDate(jdToDate(item.mid_observation_jd)) }}
                </template>
                <template v-else>
                  {{ formatDate(item.start_time || item.date) }}
                </template>
              </template>
              <template #item.main_targets="{ item }">
                <div class="d-flex flex-wrap gap-1">
                  <v-chip
                    v-for="t in getMainTargets(item)"
                    :key="t.name"
                    size="x-small"
                    variant="outlined"
                    color="primary"
                    class="mr-1"
                    :to="t.href"
                    link
                  >
                    {{ t.name }}
                  </v-chip>
                  <span v-if="getMainTargets(item).length === 0" class="text-secondary text-body-small">—</span>
                </div>
              </template>
              <template #item.photometry="{ item }">
                <v-icon :color="getBool(item, ['photometry', 'has_photometry']) ? 'success' : 'disabled'">{{ getBool(item, ['photometry', 'has_photometry']) ? 'mdi-check-circle' : 'mdi-close-circle' }}</v-icon>
              </template>
              <template #item.spectroscopy="{ item }">
                <v-icon :color="getBool(item, ['spectroscopy', 'has_spectroscopy']) ? 'success' : 'disabled'">{{ getBool(item, ['spectroscopy', 'has_spectroscopy']) ? 'mdi-check-circle' : 'mdi-close-circle' }}</v-icon>
              </template>
              <template #item.n_light="{ item }">{{ getCount(item, ['n_light', 'n_lights', 'lights']) ?? '—' }}</template>
              <template #item.n_flat="{ item }">{{ getCount(item, ['n_flat', 'n_flats', 'flats']) ?? '—' }}</template>
              <template #item.n_dark="{ item }">{{ getCount(item, ['n_dark', 'n_darks', 'darks']) ?? '—' }}</template>
              <template #item.tags="{ item }">
                <div class="d-flex flex-wrap gap-1">
                  <TagChip v-for="tag in normalizeTags(item.tags)" :key="tag.name" :tag="tag" size="x-small" />
                  <span v-if="!item?.tags || normalizeTags(item.tags).length === 0" class="text-secondary text-body-small">—</span>
                </div>
              </template>
              <template #item.status="{ item }">
                <v-chip :color="getStatusColor(item.status || item.reduction_status)" size="small">
                  {{ item.status || item.reduction_status || 'n/a' }}
                </v-chip>
              </template>
              <template #no-data>
                <div class="text-secondary text-body-small">No runs found.</div>
              </template>
            </v-data-table>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>

    <v-row v-else-if="hasSearched">
      <v-col cols="12">
        <v-alert type="info" variant="tonal">No results. Try another name, alias, or coordinates.</v-alert>
      </v-col>
    </v-row>

    <AttentionPanel class="mb-6" />
    <PublicDashboard />
  </v-container>
</template>

<script setup>
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '@/services/api'
import { getStatusColor } from '@/utils/status'
import { formatDateTime, jdToDate } from '@/utils/datetime'
import TagChip from '@/components/ui/TagChip.vue'
import StarField from '@/components/ui/StarField.vue'
import AttentionPanel from '@/components/dashboard/AttentionPanel.vue'
import PublicDashboard from '@/components/dashboard/PublicDashboard.vue'

const route = useRoute()
const router = useRouter()
const query = ref('')
const searching = ref(false)
const searchingRuns = ref(false)
const hasSearched = ref(false)
const error = ref('')
const objects = ref([])
const runs = ref([])

const objectHeaders = [
  { title: 'Name', key: 'name' },
  { title: 'Object Type', key: 'object_type' },
  { title: 'RA', key: 'ra' },
  { title: 'Dec', key: 'dec' },
  { title: 'Lights', key: 'n_light' },
  { title: 'Light Exp. Time', key: 'light_expo_time' },
  { title: 'Photometry', key: 'photometry' },
  { title: 'Spectroscopy', key: 'spectroscopy' },
  { title: 'Tags', key: 'tags' },
  { title: 'Observation Runs', key: 'observation_runs' },
]

const runHeaders = [
  { title: 'Name', key: 'name' },
  { title: 'Date', key: 'date' },
  { title: 'Main Targets', key: 'main_targets' },
  { title: 'Photometry', key: 'photometry' },
  { title: 'Spectroscopy', key: 'spectroscopy' },
  { title: 'Lights', key: 'n_light' },
  { title: 'Flats', key: 'n_flat' },
  { title: 'Darks', key: 'n_dark' },
  { title: 'Tags', key: 'tags' },
  { title: 'Status', key: 'status' },
]

const extractRunList = (value) => {
  if (Array.isArray(value?.results)) return value.results
  if (Array.isArray(value?.items)) return value.items
  if (Array.isArray(value)) return value
  return []
}

const mergeRunsById = (...groups) => {
  const merged = []
  const seen = new Set()
  for (const group of groups) {
    for (const x of group || []) {
      const id = x?.pk || x?.id
      if (id && !seen.has(id)) {
        seen.add(id)
        merged.push(x)
      }
    }
  }
  return merged
}

const searchExamples = ['M67', 'NGC 7000', '08:51:23 +11:48:50 10\'']

const runExample = (example) => {
  query.value = example
  doSearch()
}

const clearSearch = () => {
  query.value = ''
  if (route.query.q) router.replace({ query: { ...route.query, q: undefined } })
  hasSearched.value = false
  objects.value = []
  runs.value = []
  error.value = ''
}

const doSearch = async () => {
  // Keep the search in the URL (?q=...): back button, links, and the app bar search use it
  const q = String(query.value || '').trim()
  if ((route.query.q || '') !== q) router.replace({ query: { ...route.query, q: q || undefined } })
  error.value = ''
  searching.value = true
  searchingRuns.value = true
  objects.value = []
  runs.value = []
  try {
    const parsed = parseCoordinates(query.value)
    if (parsed) {
      const { raDeg, decDeg, radiusArcsec } = parsed
      const res = await api.getObjectsVuetify({ page: 1, itemsPerPage: 50, ra: raDeg, dec: decDeg, radius: radiusArcsec })
      objects.value = res.items || []
      runs.value = await fetchRunsForObjects(objects.value)
    } else {
      const search = String(query.value || '').trim()
      const requests = [
        api.getObjectsVuetify({ page: 1, itemsPerPage: 50, search }),
      ]
      if (search) {
        requests.push(api.getObservationRuns({ page: 1, limit: 200, aux_object: search }))
      }
      const [res, auxRunsRes] = await Promise.all(requests)
      objects.value = res.items || []
      const auxRuns = auxRunsRes ? extractRunList(auxRunsRes) : []
      const targetRuns = await fetchRunsForObjects(objects.value)
      runs.value = mergeRunsById(targetRuns, auxRuns)
    }
  } catch (e) {
    error.value = 'Search failed.'
    console.error(e)
  } finally {
    searching.value = false
    hasSearched.value = true
  }
}

const fetchRunsForObjects = async (objs) => {
  try {
    const names = Array.from(new Set(
      (objs || []).flatMap(o => [o?.name, o?.search_match_via].filter(Boolean)),
    ))
    if (names.length === 0) { return [] }
    // Fetch in batches to avoid too many requests
    const take = names.slice(0, 10)
    const promises = take.map(n => api.getObservationRuns({ page: 1, limit: 200, target: n }))
    const results = await Promise.allSettled(promises)
    const merged = []
    const seen = new Set()
    for (const r of results) {
      if (r.status === 'fulfilled') {
        for (const x of extractRunList(r.value)) {
          const id = x?.pk || x?.id
          if (id && !seen.has(id)) { seen.add(id); merged.push(x) }
        }
      }
    }
    return merged
  } catch (e) {
    console.error(e)
    return []
  } finally {
    searchingRuns.value = false
  }
}

const formatDate = (value) => {
  if (!value) return 'N/A'
  return formatDateTime(value, { dateStyle: 'short' })
}

const formatRA = (ra) => {
  if (ra === undefined || ra === null) return '—'
  const hours = Math.floor(ra / 15)
  const minutes = Math.floor((ra % 15) * 4)
  const seconds = ((ra % 15) * 4 - minutes) * 60
  return `${hours.toString().padStart(2, '0')}h ${minutes.toString().padStart(2, '0')}m ${seconds.toFixed(1)}s`
}

const formatDec = (dec) => {
  if (dec === undefined || dec === null) return '—'
  const sign = dec >= 0 ? '+' : '-'
  const absDec = Math.abs(dec)
  const degrees = Math.floor(absDec)
  const minutes = Math.floor((absDec - degrees) * 60)
  const seconds = ((absDec - degrees) * 60 - minutes) * 60
  return `${sign}${degrees.toString().padStart(2, '0')}° ${minutes.toString().padStart(2, '0')}' ${seconds.toFixed(1)}"`
}

// Helpers copied to mirror other views
const getMainTargets = (item) => {
  // prefer item.main_targets (array of names or objects), or build from nested objects
  if (Array.isArray(item?.main_targets)) {
    return item.main_targets
      .map(t => typeof t === 'string' ? { name: t, id: undefined } : { name: t?.name || String(t), id: t?.pk || t?.id })
      .map(t => ({ ...t, href: t.id ? `/objects/${t.id}` : undefined }))
      .filter(t => !!t.name)
  }
  if (Array.isArray(item?.objects)) {
    return item.objects
      .filter(o => o?.is_main)
      .map(o => ({ name: o?.name, id: o?.pk || o?.id, href: (o?.pk || o?.id) ? `/objects/${o.pk || o.id}` : undefined }))
      .filter(t => !!t.name)
  }
  return []
}

const getBool = (item, keys) => {
  for (const k of keys) {
    if (item?.[k] === true) return true
    if (item?.[k] === false) return false
  }
  return false
}

const normalizeTags = (tags) => {
  if (!tags) return []
  if (Array.isArray(tags)) {
    return tags.map(t => {
      if (typeof t === 'string') return { name: t, color: undefined }
      return { name: t?.name || t?.label || String(t), color: t?.color }
    })
  }
  return []
}

const getCount = (item, keys) => {
  for (const k of keys) {
    const v = item?.[k]
    if (typeof v === 'number') return v
  }
  return null
}

function parseCoordinates(input) {
  if (!input) return null
  const s = String(input).trim()
  // Try to find two tokens with time-like structure and an optional radius
  const tokens = s.split(/\s+/)
  const timeLike = tokens.filter(t => /\d{1,2}:\d{1,2}:\d{1,2}(?:\.\d+)?/.test(t))
  if (timeLike.length >= 2) {
    const raStr = timeLike[0]
    const decStr = timeLike[1]
    const rest = tokens.filter(t => t !== raStr && t !== decStr).join(' ')
    const raDeg = hmsToDeg(raStr)
    const decDeg = dmsToDeg(decStr)
    if (raDeg == null || decDeg == null) return null
    const { value: radiusArcsec } = parseRadius(rest) || { value: 60 } // default 60 arcsec
    return { raDeg, decDeg, radiusArcsec }
  }
  return null
}

function hmsToDeg(hms) {
  const m = String(hms).match(/^(\d{1,2}):(\d{1,2}):(\d{1,2}(?:\.\d+)?)$/)
  if (!m) return null
  const h = Number(m[1]); const mi = Number(m[2]); const s = Number(m[3])
  if (!Number.isFinite(h) || !Number.isFinite(mi) || !Number.isFinite(s)) return null
  if (mi >= 60 || s >= 60) return null
  return (h + mi / 60 + s / 3600) * 15
}

function dmsToDeg(dms) {
  const m = String(dms).match(/^([+\-]?)(\d{1,2}):(\d{1,2}):(\d{1,2}(?:\.\d+)?)$/)
  if (!m) return null
  const sign = m[1] === '-' ? -1 : 1
  const d = Number(m[2]); const mi = Number(m[3]); const s = Number(m[4])
  if (!Number.isFinite(d) || !Number.isFinite(mi) || !Number.isFinite(s)) return null
  if (d > 90 || mi >= 60 || s >= 60) return null
  const val = d + mi / 60 + s / 3600
  return sign * val
}

function parseRadius(str) {
  if (!str) return null
  const m = String(str).match(/(\d+(?:\.\d+)?)\s*(arcsec|arcmin|deg|"|'|m)/i)
  if (!m) return null
  const v = Number(m[1])
  const u = m[2].toLowerCase()
  if (!Number.isFinite(v)) return null
  if (u === 'arcsec' || u === '"') return { value: v }
  if (u === 'arcmin' || u === 'm' || u === "'") return { value: v * 60 }
  if (u === 'deg') return { value: v * 3600 }
  return null
}

// Search from the URL (?q=...), e.g. submitted in the app bar search on another page
watch(() => route.query.q, (q) => {
  const value = String(q || '').trim()
  if (value && value !== String(query.value || '').trim()) {
    query.value = value
    doSearch()
  }
}, { immediate: true })
</script>

<style scoped>
.home-intro {
  max-width: 72ch;
}
/* Search area as a night-sky header (same in both themes): dark blue gradient + star field */
.home-hero {
  position: relative;
  overflow: hidden;
  isolation: isolate;
  padding: 36px 32px 28px;
  border-radius: 12px;
  color: #eef4fc;
  background:
    radial-gradient(ellipse at 85% 0%, rgba(102, 189, 234, 0.22), transparent 55%),
    linear-gradient(160deg, #0d2238 0%, #163759 55%, #1e4c76 100%);
}
.home-hero > :not(.star-field) {
  position: relative;
  z-index: 1;
}
.home-hero h1 {
  color: #ffffff;
}
/* Secondary text on the dark header (>= 4.5:1 on the lightest gradient stop) */
.home-hero .text-medium-emphasis {
  color: rgba(238, 244, 252, 0.85) !important;
  opacity: 1 !important;
}
.home-hero :deep(.v-chip) {
  color: #eef4fc;
}
.home-search {
  display: flex;
  gap: 12px;
  align-items: center;
}
.home-search-field {
  flex: 1 1 auto;
}
.home-search-field :deep(input) {
  font-size: 1.1rem;
}
@media (max-width: 600px) {
  .home-hero {
    padding: 20px 16px;
  }
  .home-hero h1 {
    font-size: 1.625rem;
    line-height: 1.25;
  }
  .home-search {
    flex-direction: column;
    align-items: stretch;
  }
}

.cell-truncate {
  display: inline-block;
  max-width: 320px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  vertical-align: bottom;
}
</style>