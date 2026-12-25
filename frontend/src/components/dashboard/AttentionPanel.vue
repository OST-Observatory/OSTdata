<template>
  <!-- Open review/maintenance tasks; only for users with admin ACLs, each item only with its ACL -->
  <v-card v-if="visible" class="attention-panel" variant="outlined">
    <v-card-title class="d-flex align-center ga-2 text-body-large font-weight-medium">
      <v-icon icon="mdi-clipboard-check-outline" size="20" aria-hidden="true" />
      Needs attention
      <v-spacer />
      <v-btn variant="text" size="small" to="/admin" append-icon="mdi-chevron-right">Admin</v-btn>
    </v-card-title>
    <v-card-text class="pt-0">
      <v-skeleton-loader v-if="loading" type="list-item@2" />
      <template v-else>
        <div v-if="open.length" class="attention-list">
          <router-link
            v-for="item in open"
            :key="item.key"
            :to="item.to"
            class="attention-item"
          >
            <v-icon
              :icon="item.severity === 'error' ? 'mdi-alert-circle' : 'mdi-alert'"
              :color="item.severity === 'error' ? 'error' : 'warning'"
              size="20"
              :aria-label="item.severity === 'error' ? 'Error' : 'Warning'"
            />
            <span class="attention-count">{{ formatInteger(item.count) }}</span>
            <span class="attention-label">{{ item.label }}</span>
          </router-link>
        </div>
        <div v-if="clear.length" class="d-flex align-center ga-2 text-body-medium text-medium-emphasis" :class="{ 'mt-3': open.length }">
          <v-icon icon="mdi-check-circle" color="success" size="18" aria-label="OK" />
          <span v-if="!open.length">Nothing needs attention right now.</span>
          <span v-else>All clear: {{ clear.map(i => i.label.toLowerCase()).join(', ') }}.</span>
        </div>
      </template>
    </v-card-text>
  </v-card>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { api } from '@/services/api'
import { useAuthStore } from '@/store/auth'
import { formatInteger } from './format'

const auth = useAuthStore()
const items = ref([])
const loading = ref(false)
const loaded = ref(false)

const visible = computed(() => auth.canAccessAdmin && (loading.value || items.value.length > 0))
const open = computed(() => items.value.filter(i => i.count > 0))
const clear = computed(() => items.value.filter(i => !i.count))

async function load() {
  if (!auth.canAccessAdmin || loaded.value || loading.value) return
  loading.value = true
  try {
    const res = await api.getDashboardAttention()
    items.value = Array.isArray(res?.items) ? res.items : []
  } catch {
    // Optional panel: hide it when the counts cannot be loaded
    items.value = []
  } finally {
    loading.value = false
    loaded.value = true
  }
}

// The user is loaded asynchronously after a page reload, so wait for the ACLs
watch(() => auth.canAccessAdmin, load, { immediate: true })
</script>

<style scoped>
.attention-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 8px;
}
.attention-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  color: rgb(var(--v-theme-on-surface));
  text-decoration: none;
  transition: background-color 0.15s ease;
}
.attention-item:hover,
.attention-item:focus-visible {
  background-color: rgba(var(--v-theme-on-surface), 0.06);
}
.attention-count {
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.attention-label {
  font-size: 0.875rem;
}
</style>
