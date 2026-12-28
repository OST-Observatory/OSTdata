<template>
  <!-- Actions for the selected table rows; only shown while something is selected and (from 800px)
       sticks below the app bar while scrolling through the table -->
  <v-expand-transition>
    <div v-if="count > 0" class="bulk-action-bar mb-3" role="region" aria-label="Actions for selected rows">
      <v-sheet rounded="lg" class="bulk-action-bar__sheet">
        <v-btn icon="mdi-close" variant="text" size="small" density="comfortable" aria-label="Clear selection" @click="emit('clear')" />
        <span class="bulk-action-bar__count">{{ count }} selected</span>
        <v-spacer />
        <div class="bulk-action-bar__actions">
          <slot />
        </div>
      </v-sheet>
    </div>
  </v-expand-transition>
</template>

<script setup>
defineProps({
  count: { type: Number, default: 0 },
})
const emit = defineEmits(['clear'])
</script>

<style scoped>
/* Sticky below the app bar only on wider screens; on phones the wrapped buttons would cover too much */
@media (min-width: 800px) {
  .bulk-action-bar {
    position: sticky;
    top: 72px;
    z-index: 3;
  }
}

.bulk-action-bar__sheet {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 6px 12px 6px 6px;
  /* Opaque, primary-tinted background so the sticky bar does not show the table through it */
  background: color-mix(in srgb, rgb(var(--v-theme-primary)) 14%, rgb(var(--v-theme-surface)));
  border: 1px solid rgba(var(--v-theme-primary), 0.35);
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.12);
}

.bulk-action-bar__count {
  font-weight: 600;
}

.bulk-action-bar__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
</style>
