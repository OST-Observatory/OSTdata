<template>
  <!-- Compact filter bar for list pages: main search field + "Filters" button that expands the
       remaining filters; active filters are shown as removable chips -->
  <v-card class="filter-bar mb-4">
    <div class="filter-bar__row">
      <div class="filter-bar__search">
        <slot name="search" />
      </div>
      <v-btn
        variant="tonal"
        :color="advancedCount ? 'primary' : undefined"
        prepend-icon="mdi-tune-variant"
        :append-icon="isOpen ? 'mdi-chevron-up' : 'mdi-chevron-down'"
        :aria-expanded="isOpen ? 'true' : 'false'"
        :aria-controls="panelId"
        class="filter-bar__toggle"
        @click="isOpen = !isOpen"
      >
        Filters
        <v-badge v-if="advancedCount" inline :content="advancedCount" color="primary" class="ml-1" />
      </v-btn>
      <slot name="actions" />
    </div>

    <v-expand-transition>
      <div v-show="isOpen" :id="panelId" class="filter-bar__panel">
        <slot />
      </div>
    </v-expand-transition>

    <div v-if="chips.length" class="filter-bar__chips" aria-label="Active filters">
      <v-chip
        v-for="chip in chips"
        :key="chip.key"
        size="small"
        closable
        :close-label="`Remove filter ${chip.label}`"
        @click:close="emit('remove', chip.key)"
      >
        {{ chip.label }}
      </v-chip>
      <v-btn variant="text" size="small" density="comfortable" prepend-icon="mdi-filter-remove" @click="emit('reset')">
        Clear all
      </v-btn>
    </div>
  </v-card>
</template>

<script setup>
import { computed, ref, watch } from 'vue'

const props = defineProps({
  // Active filters: [{ key, label }], key is passed back with the "remove" event
  chips: { type: Array, default: () => [] },
  // Chip keys that belong to the always visible search field (not counted on the Filters button)
  searchKeys: { type: Array, default: () => ['q'] },
  // Open state of the filter panel (v-model:expanded); uncontrolled when not bound
  expanded: { type: Boolean, default: undefined },
})
const emit = defineEmits(['remove', 'reset', 'update:expanded'])

const panelId = `filter-bar-panel-${Math.random().toString(36).slice(2, 9)}`

const localOpen = ref(false)
watch(() => props.expanded, (v) => { if (v !== undefined) localOpen.value = v }, { immediate: true })
const isOpen = computed({
  get: () => localOpen.value,
  set: (v) => { localOpen.value = v; emit('update:expanded', v) },
})

const advancedCount = computed(() => props.chips.filter(c => !props.searchKeys.includes(c.key)).length)
</script>

<style scoped>
.filter-bar__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  padding: 12px 16px;
}

.filter-bar__search {
  flex: 1 1 280px;
  min-width: 0;
}

.filter-bar__toggle {
  flex: 0 0 auto;
}

.filter-bar__panel {
  border-top: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
  padding: 16px;
}

.filter-bar__chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  padding: 0 16px 12px;
}

.filter-bar__panel + .filter-bar__chips {
  padding-top: 12px;
}
</style>
