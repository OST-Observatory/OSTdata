<template>
  <v-container class="py-4 admin-page">
    <header class="mb-6">
      <h1 class="text-headline-large mb-1">Admin</h1>
      <p class="text-body-medium text-medium-emphasis mb-0">
        Administration and maintenance tools for the archive.
      </p>
    </header>

    <v-row class="admin-groups">
      <v-col v-for="group in adminGroups" :key="group.title" cols="12" :md="group.half ? 6 : 12" class="admin-group-col">
        <section class="admin-group" :aria-labelledby="`admin-group-${group.key}`">
          <h2 :id="`admin-group-${group.key}`" class="admin-group__title">
            <v-icon :icon="group.icon" size="20" class="mr-2" aria-hidden="true" />
            {{ group.title }}
          </h2>
          <v-row density="comfortable">
            <v-col v-for="tile in group.tiles" :key="tile.to" cols="12" sm="6" :lg="group.half ? 6 : 12 / group.tiles.length">
              <!-- The whole card is clickable via the stretched title link; secondary links sit above it -->
              <v-card variant="outlined" class="admin-tile h-100">
                <div class="admin-tile__body">
                  <v-avatar :color="tile.avatarColor" variant="tonal" size="40" rounded="lg" class="flex-shrink-0">
                    <v-icon :icon="tile.icon" size="22" />
                  </v-avatar>
                  <div class="admin-tile__text">
                    <router-link :to="tile.to" class="admin-tile__link">{{ tile.title }}</router-link>
                    <p class="admin-tile__desc">{{ tile.description }}</p>
                    <div v-if="tile.secondaryTo || (tile.to === '/admin/health' && watchdogErrorCount > 0)" class="admin-tile__extra">
                      <v-btn
                        v-if="tile.secondaryTo"
                        variant="text"
                        size="small"
                        density="comfortable"
                        color="primary"
                        append-icon="mdi-chevron-right"
                        class="px-1"
                        :to="tile.secondaryTo"
                      >
                        {{ tile.secondaryLabel }}
                      </v-btn>
                      <v-chip
                        v-if="tile.to === '/admin/health' && watchdogErrorCount > 0"
                        color="error"
                        size="small"
                        variant="tonal"
                        prepend-icon="mdi-alert-circle-outline"
                      >
                        {{ watchdogErrorCount }} file watcher {{ watchdogErrorCount === 1 ? 'error' : 'errors' }}
                      </v-chip>
                    </div>
                  </div>
                  <v-icon icon="mdi-chevron-right" class="admin-tile__chevron" aria-hidden="true" />
                </div>
              </v-card>
            </v-col>
          </v-row>
        </section>
      </v-col>
    </v-row>
  </v-container>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { api } from '@/services/api'
import { useAuthStore } from '@/store/auth'

const auth = useAuthStore()
const canViewHealth = computed(
  () => auth.hasPerm('users.acl_system_health_view') || auth.hasPerm('acl_system_health_view'),
)
const watchdogErrorCount = ref(0)

onMounted(async () => {
  if (!canViewHealth.value) return
  try {
    const status = await api.adminWatchdogStatus(false)
    watchdogErrorCount.value = status?.error_count || 0
  } catch {
    /* badge is optional */
  }
})

// Tiles grouped by topic; secondary links open a related Data Files preset
const tile = (title, description, icon, avatarColor, to, extra = {}) => ({ title, description, icon, avatarColor, to, ...extra })

const adminGroups = [
  {
    key: 'quality',
    title: 'Data quality',
    icon: 'mdi-check-decagram-outline',
    tiles: [
      tile('Exposure Type Review', 'Files with unknown effective exposure type or header/classifier disagreement (Data Files page).',
        'mdi-filter-variant', 'cyan', '/datafiles?preset=exposure_review',
        { secondaryTo: '/datafiles?preset=disagreement', secondaryLabel: 'Header ≠ classifier' }),
      tile('Spectrograph Suggestions', 'Evaluate the run-majority and path heuristics and accept or reject their suggestions.',
        'mdi-lightbulb-on-outline', 'amber', '/datafiles?preset=spectrograph_suggestions'),
      tile('Spectrograph Files', 'All DADOS, BACHES, UVEX and Einsteinturm files; invalid exposure type/spectrograph combinations.',
        'mdi-chart-timeline-variant', 'indigo', '/datafiles?preset=spectrograph_files',
        { secondaryTo: '/datafiles?preset=invalid', secondaryLabel: 'Invalid combinations' }),
    ],
  },
  {
    key: 'processing',
    title: 'Objects & processing',
    icon: 'mdi-cogs',
    tiles: [
      tile('Objects', 'Create objects and upload preview images for solar-system targets.', 'mdi-creation', 'deep-purple', '/admin/objects'),
      tile('Plate Solving', 'Trigger and monitor plate solving for light frames.', 'mdi-crosshairs-gps', 'blue-grey', '/admin/plate-solving'),
      tile('Auxiliary Objects', 'Bulk SIMBAD field lookups and background queue for observation runs.', 'mdi-star-circle-outline', 'deep-orange', '/admin/aux-objects'),
      tile('Download Jobs', 'Monitor download jobs and cancel stuck tasks.', 'mdi-download-network-outline', 'teal', '/admin/jobs'),
    ],
  },
  {
    key: 'system',
    title: 'System',
    half: true,
    icon: 'mdi-server-outline',
    tiles: [
      tile('Health', 'Quick system diagnostics (API, Celery, storage).', 'mdi-heart-pulse', 'green', '/admin/health'),
      tile('Data Maintenance', 'Cleanup, reconcile, orphans, and banner settings.', 'mdi-database-cog-outline', 'orange', '/admin/maintenance'),
    ],
  },
  {
    key: 'users',
    title: 'Users & audit',
    half: true,
    icon: 'mdi-account-group-outline',
    tiles: [
      tile('Users & Roles', 'Manage user activation and staff roles.', 'mdi-account-cog-outline', 'primary', '/admin/users'),
      tile('Audit log', 'Recent edits to objects, runs, data files, identifiers, and tags.', 'mdi-history', 'brown', '/admin/audit-log'),
    ],
  },
]
</script>

<style scoped>
.admin-page {
  max-width: 1280px;
}

.admin-group-col {
  padding-block: 10px;
}

.admin-group__title {
  display: flex;
  align-items: center;
  font-size: 1rem;
  font-weight: 600;
  letter-spacing: 0.01em;
  margin-bottom: 10px;
  color: rgba(var(--v-theme-on-surface), 0.85);
}

.admin-tile {
  position: relative;
  transition: border-color 0.2s ease, box-shadow 0.2s ease, background-color 0.2s ease;
}

.admin-tile:hover,
.admin-tile:focus-within {
  border-color: rgba(var(--v-theme-primary), 0.55);
  background-color: rgba(var(--v-theme-primary), 0.04);
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.08);
}

.admin-tile__body {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  padding: 14px 12px 14px 16px;
}

.admin-tile__text {
  flex: 1 1 auto;
  min-width: 0;
}

/* Stretched link: its ::after covers the whole card, so the card is one click target */
.admin-tile__link {
  font-size: 1.0625rem;
  font-weight: 600;
  line-height: 1.3;
  color: rgb(var(--v-theme-on-surface));
  text-decoration: none;
}

.admin-tile__link::after {
  content: '';
  position: absolute;
  inset: 0;
  border-radius: inherit;
}

.admin-tile__link:focus-visible {
  outline: none;
}

.admin-tile:has(.admin-tile__link:focus-visible) {
  outline: 2px solid rgb(var(--v-theme-primary));
  outline-offset: 2px;
}

.admin-tile__desc {
  margin: 4px 0 0;
  font-size: 0.875rem;
  line-height: 1.45;
  color: rgba(var(--v-theme-on-surface), 0.72);
}

/* Secondary links and badges stay clickable above the stretched link */
.admin-tile__extra {
  position: relative;
  z-index: 1;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 6px;
  margin-left: -4px;
  /* Only the buttons catch clicks; gaps and the badge fall through to the card link */
  pointer-events: none;
}

.admin-tile__extra .v-btn {
  pointer-events: auto;
}

.admin-tile__chevron {
  align-self: center;
  opacity: 0.45;
  transition: opacity 0.2s ease, transform 0.2s ease;
}

.admin-tile:hover .admin-tile__chevron {
  opacity: 0.9;
  transform: translateX(2px);
}
</style>
