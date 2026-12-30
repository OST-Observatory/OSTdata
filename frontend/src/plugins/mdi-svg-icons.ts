/*
 * Vuetify icon set "mdi" as SVG: the existing "mdi-..." names (and Vuetify's own mdi aliases) render the
 * path of @mdi/js instead of a glyph of the @mdi/font webfont. Same icon version, so the same symbols, but
 * only the icons in use are bundled (mdi-icons.generated.js, written by scripts/generate-mdi-icons.mjs).
 */
import { defineComponent, h, type PropType } from 'vue'
import { mdi as svgIconSet } from 'vuetify/iconsets/mdi-svg'
import type { IconSet } from 'vuetify'
import { MDI_ICONS } from './mdi-icons.generated.js'

const paths: Record<string, string> = MDI_ICONS

const MdiSvgIcon = defineComponent({
  name: 'MdiSvgIcon',
  inheritAttrs: false,
  props: {
    icon: { type: [String, Array, Object, Function] as PropType<unknown> },
    tag: { type: [String, Object, Function] as PropType<unknown>, required: true },
  },
  setup(props, { attrs }) {
    // Unknown names render an empty icon, as a missing glyph of the webfont did
    return () => h(svgIconSet.component as any, {
      ...attrs,
      tag: props.tag,
      icon: typeof props.icon === 'string' ? (paths[props.icon] ?? '') : props.icon,
    })
  },
})

export const mdiSvg: IconSet = { component: MdiSvgIcon as IconSet['component'] }
