<template>
  <v-container class="py-4 admin-page">
    <header class="mb-6">
      <h1 class="text-headline-large mb-1">Admin</h1>
      <p class="text-body-medium text-medium-emphasis mb-0">
        Administration and maintenance tools for the archive.
      </p>
    </header>

    <v-row>
      <v-col
        v-for="tile in adminTiles"
        :key="tile.to"
        cols="12"
        sm="6"
        lg="4"
      >
        <v-card
          variant="outlined"
          class="admin-tile h-100 d-flex flex-column"
          :class="{ 'admin-tile--featured': tile.featured }"
        >
          <v-card-item class="pb-2">
            <template #prepend>
              <v-avatar
                :color="tile.avatarColor"
                variant="tonal"
                size="44"
                rounded="lg"
              >
                <v-icon :icon="tile.icon" size="24" />
              </v-avatar>
            </template>
            <v-card-title class="text-title-large py-0">{{ tile.title }}</v-card-title>
            <v-card-subtitle class="text-wrap mt-2 opacity-90">
              {{ tile.description }}
            </v-card-subtitle>
            <!-- Secondary link sits below the description, so the primary buttons line up at the card bottom -->
            <v-btn
              v-if="tile.secondaryTo"
              variant="text"
              size="small"
              color="primary"
              append-icon="mdi-chevron-right"
              class="mt-2 px-1"
              :to="tile.secondaryTo"
              :aria-label="tile.secondaryAriaLabel"
            >
              {{ tile.secondaryLabel }}
            </v-btn>
            <v-chip
              v-if="tile.to === '/admin/health' && watchdogErrorCount > 0"
              color="error"
              size="small"
              variant="tonal"
              prepend-icon="mdi-alert-circle-outline"
              class="mt-2"
              :to="{ path: '/admin/health' }"
            >
              {{ watchdogErrorCount }} file watcher {{ watchdogErrorCount === 1 ? 'error' : 'errors' }}
            </v-chip>
          </v-card-item>

          <v-spacer />

          <v-card-actions class="px-4 pb-4 pt-0">
            <v-btn
              color="primary"
              :variant="tile.featured ? 'flat' : 'tonal'"
              :prepend-icon="tile.actionIcon"
              :to="tile.to"
              block
              :aria-label="tile.ariaLabel"
            >
              {{ tile.actionLabel }}
            </v-btn>
          </v-card-actions>
        </v-card>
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

const adminTiles = [
  {
    title: 'Users & Roles',
    description: 'Manage user activation and staff roles.',
    icon: 'mdi-account-cog-outline',
    avatarColor: 'primary',
    to: '/admin/users',
    actionLabel: 'Open Users',
    actionIcon: 'mdi-arrow-right',
    ariaLabel: 'Open Users management',
    featured: true,
  },
  {
    title: 'Audit log',
    description: 'Recent edits to objects, runs, data files, identifiers, and tags.',
    icon: 'mdi-history',
    avatarColor: 'brown',
    to: '/admin/audit-log',
    actionLabel: 'Open audit log',
    actionIcon: 'mdi-arrow-right',
    ariaLabel: 'Open audit log',
    featured: true,
  },
  {
    title: 'Download Jobs',
    description: 'Monitor download jobs and cancel stuck tasks.',
    icon: 'mdi-download-network-outline',
    avatarColor: 'teal',
    to: '/admin/jobs',
    actionLabel: 'Open Download Jobs',
    actionIcon: 'mdi-arrow-right',
    ariaLabel: 'Open Download Jobs',
    featured: true,
  },
  {
    title: 'Health',
    description: 'Quick system diagnostics (API, Celery, storage).',
    icon: 'mdi-heart-pulse',
    avatarColor: 'green',
    to: '/admin/health',
    actionLabel: 'Open Health',
    actionIcon: 'mdi-arrow-right',
    ariaLabel: 'Open Health',
    featured: true,
  },
  {
    title: 'Data Maintenance',
    description: 'Cleanup, reconcile, orphans, and banner settings.',
    icon: 'mdi-database-cog-outline',
    avatarColor: 'orange',
    to: '/admin/maintenance',
    actionLabel: 'Open Maintenance',
    actionIcon: 'mdi-arrow-right',
    ariaLabel: 'Open Maintenance',
    featured: true,
  },
  {
    title: 'Objects',
    description: 'Create objects and upload preview images for solar-system targets.',
    icon: 'mdi-creation',
    avatarColor: 'deep-purple',
    to: '/admin/objects',
    actionLabel: 'Objects admin page',
    actionIcon: 'mdi-arrow-right',
    ariaLabel: 'Open Objects admin',
    featured: true,
  },
  {
    title: 'Exposure Type Review',
    description: 'Files with unknown effective exposure type or header/classifier disagreement (Data Files page).',
    icon: 'mdi-filter-variant',
    avatarColor: 'cyan',
    to: '/datafiles?preset=exposure_review',
    actionLabel: 'Open Review',
    actionIcon: 'mdi-arrow-right',
    ariaLabel: 'Open Exposure Type Review',
    secondaryTo: '/datafiles?preset=disagreement',
    secondaryLabel: 'Header ≠ classifier',
    secondaryAriaLabel: 'Open files where header and classifier disagree',
    featured: true,
  },
  {
    title: 'Spectrograph Suggestions',
    description: 'Evaluate the run-majority and path heuristics and accept or reject their suggestions.',
    icon: 'mdi-lightbulb-on-outline',
    avatarColor: 'amber',
    to: '/datafiles?preset=spectrograph_suggestions',
    actionLabel: 'Open Suggestions',
    actionIcon: 'mdi-arrow-right',
    ariaLabel: 'Open Spectrograph Suggestions',
    featured: true,
  },
  {
    title: 'Spectrograph Files',
    description: 'All DADOS, BACHES, UVEX and Einsteinturm files; invalid exposure type/spectrograph combinations.',
    icon: 'mdi-chart-timeline-variant',
    avatarColor: 'indigo',
    to: '/datafiles?preset=spectrograph_files',
    actionLabel: 'Open Spectrograph Files',
    actionIcon: 'mdi-arrow-right',
    ariaLabel: 'Open Spectrograph Files',
    secondaryTo: '/datafiles?preset=invalid',
    secondaryLabel: 'Invalid combinations',
    secondaryAriaLabel: 'Open files with invalid exposure type/spectrograph combinations',
    featured: true,
  },
  {
    title: 'Plate Solving',
    description: 'Trigger and monitor plate solving for light frames.',
    icon: 'mdi-crosshairs-gps',
    avatarColor: 'blue-grey',
    to: '/admin/plate-solving',
    actionLabel: 'Open Plate Solving',
    actionIcon: 'mdi-arrow-right',
    ariaLabel: 'Open Plate Solving',
    featured: true,
  },
  {
    title: 'Auxiliary Objects',
    description: 'Bulk SIMBAD field lookups and background queue for observation runs.',
    icon: 'mdi-star-circle-outline',
    avatarColor: 'deep-orange',
    to: '/admin/aux-objects',
    actionLabel: 'Open Auxiliary Objects',
    actionIcon: 'mdi-arrow-right',
    ariaLabel: 'Open Auxiliary Objects admin',
    featured: true,
  },
]
</script>

<style scoped>
.admin-page {
  max-width: 1280px;
}

.admin-tile {
  transition: border-color 0.2s ease, box-shadow 0.2s ease, transform 0.2s ease;
}

.admin-tile:hover {
  border-color: rgba(var(--v-theme-primary), 0.45);
  box-shadow: 0 4px 20px rgba(0, 0, 0, 0.08);
  transform: translateY(-2px);
}

.admin-tile--featured {
  border-width: 2px;
  border-color: rgba(var(--v-theme-primary), 0.35);
  background: linear-gradient(
    145deg,
    rgba(var(--v-theme-primary), 0.06) 0%,
    rgba(var(--v-theme-surface), 1) 55%
  );
}

.admin-tile--featured:hover {
  border-color: rgba(var(--v-theme-primary), 0.6);
}

.admin-tile :deep(.v-card-item) {
  align-items: flex-start;
}

.admin-tile :deep(.v-card-subtitle) {
  line-height: 1.45;
  white-space: normal;
}
</style>
