import { computed } from 'vue'
import { useTheme } from 'vuetify'

// Mark color of single-series charts, checked with the dataviz palette validator (lightness band and
// >= 3:1 contrast against the card surface): the light theme primary on #ffffff; on the dark surface
// (#243247) the dark theme primary #66bdea is too light for chart fills, so a darker step is used.
const BAR_LIGHT = '#1170ad'
const BAR_DARK = '#3f9fd6'

export function useChartColors() {
  const theme = useTheme()
  const isDark = computed(() => !!theme.global.current.value.dark)
  return {
    bar: computed(() => (isDark.value ? BAR_DARK : BAR_LIGHT)),
  }
}
