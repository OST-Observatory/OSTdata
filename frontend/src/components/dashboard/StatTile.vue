<template>
  <v-card
    variant="outlined"
    class="stat-tile h-100"
    :to="to || undefined"
    :link="!!to"
  >
    <v-card-text class="d-flex flex-column ga-1 pa-4">
      <div class="d-flex align-center ga-2 text-body-medium text-medium-emphasis">
        <v-icon v-if="icon" :icon="icon" size="18" aria-hidden="true" />
        <span>{{ label }}</span>
      </div>
      <div class="stat-tile-value">{{ value }}</div>
      <div v-if="sub" class="text-body-small text-medium-emphasis">{{ sub }}</div>
    </v-card-text>
  </v-card>
</template>

<script setup>
defineProps({
  label: { type: String, required: true },
  value: { type: String, required: true },
  sub: { type: String, default: '' },
  icon: { type: String, default: '' },
  to: { type: [String, Object], default: null },
})
</script>

<style scoped>
.stat-tile-value {
  font-size: 1.75rem;
  font-weight: 600;
  line-height: 1.2;
  color: rgb(var(--v-theme-on-surface));
}
</style>
