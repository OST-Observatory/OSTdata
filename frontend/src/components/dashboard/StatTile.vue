<template>
  <v-card
    variant="outlined"
    class="stat-tile h-100 mb-0"
    :to="to || undefined"
    :link="!!to"
  >
    <v-card-text class="d-flex flex-column ga-1 pa-4">
      <div class="d-flex align-center ga-2 text-body-medium text-medium-emphasis">
        <v-avatar v-if="icon" size="28" rounded="lg" color="primary" variant="tonal">
          <v-icon :icon="icon" size="18" aria-hidden="true" />
        </v-avatar>
        <span>{{ label }}</span>
      </div>
      <div class="d-flex align-end justify-space-between ga-3">
        <div class="stat-tile-value">{{ value }}</div>
        <div v-if="trend && trend.length > 1" class="stat-tile-trend">
          <Sparkline :series="trend" :accent="trendAccent" :format="trendFormat" :description="`${label} per month`" />
          <div class="stat-tile-trend-caption">Last {{ trend.length }} months</div>
        </div>
      </div>
      <div v-if="sub" class="text-body-small text-medium-emphasis">{{ sub }}</div>
    </v-card-text>
  </v-card>
</template>

<script setup>
import Sparkline from './Sparkline.vue'

defineProps({
  label: { type: String, required: true },
  value: { type: String, required: true },
  sub: { type: String, default: '' },
  icon: { type: String, default: '' },
  to: { type: [String, Object], default: null },
  // Optional monthly trend: [{ label, value }], oldest first
  trend: { type: Array, default: null },
  trendAccent: { type: String, default: 'currentColor' },
  trendFormat: { type: Function, default: (v) => String(v) },
})
</script>

<style scoped>
.stat-tile-value {
  font-size: 1.75rem;
  font-weight: 600;
  line-height: 1.2;
  color: rgb(var(--v-theme-on-surface));
}

.stat-tile-trend {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
}

.stat-tile-trend-caption {
  font-size: 0.6875rem;
  line-height: 1;
  color: rgba(var(--v-theme-on-surface), 0.7);
}
</style>
