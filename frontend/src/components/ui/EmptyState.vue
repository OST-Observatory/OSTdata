<template>
  <!-- Empty result of a table or section: icon, short message, optional hint and actions -->
  <div class="empty-state" :class="{ 'empty-state--compact': compact }">
    <div class="empty-state__icon" aria-hidden="true">
      <v-icon :icon="icon" :size="compact ? 20 : 28" />
    </div>
    <div class="empty-state__body">
      <div class="empty-state__text">{{ text }}</div>
      <div v-if="subtext" class="empty-state__sub">{{ subtext }}</div>
      <div v-if="$slots.actions" class="empty-state__actions">
        <slot name="actions" />
      </div>
    </div>
  </div>
</template>

<script setup>
defineProps({
  text: { type: String, default: 'No results.' },
  subtext: { type: String, default: '' },
  icon: { type: String, default: 'mdi-database-off-outline' },
  // Inline variant (icon left of the text) for small cards
  compact: { type: Boolean, default: false },
})
</script>

<style scoped>
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: 32px 16px;
  text-align: center;
}

.empty-state__icon {
  display: grid;
  place-items: center;
  width: 56px;
  height: 56px;
  border-radius: 50%;
  color: rgb(var(--v-theme-primary));
  background: rgba(var(--v-theme-primary), 0.1);
}

.empty-state__text {
  font-size: 1rem;
  font-weight: 600;
  color: rgb(var(--v-theme-on-surface));
}

.empty-state__sub {
  margin-top: 4px;
  font-size: 0.875rem;
  color: rgba(var(--v-theme-on-surface), 0.72);
}

.empty-state__actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
  margin-top: 12px;
}

.empty-state--compact {
  flex-direction: row;
  align-items: flex-start;
  gap: 10px;
  padding: 8px 0;
  text-align: left;
}

.empty-state--compact .empty-state__icon {
  width: 36px;
  height: 36px;
  flex: 0 0 auto;
}

.empty-state--compact .empty-state__text {
  font-size: 0.875rem;
}

.empty-state--compact .empty-state__actions {
  justify-content: flex-start;
}
</style>
