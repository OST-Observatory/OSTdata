<template>
  <!-- Decorative star field (fixed seed, so the sky looks the same on every visit) -->
  <svg class="star-field" viewBox="0 0 1200 320" preserveAspectRatio="xMidYMid slice" aria-hidden="true" focusable="false">
    <circle v-for="(s, i) in stars" :key="i" :cx="s.x" :cy="s.y" :r="s.r" :fill-opacity="s.o" fill="#ffffff" />
  </svg>
</template>

<script setup>
const props = defineProps({
  count: { type: Number, default: 150 },
  seed: { type: Number, default: 20240313 },
})

// Small deterministic PRNG (mulberry32)
function mulberry32(a) {
  return () => {
    a |= 0
    a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

const rand = mulberry32(props.seed)
// Mostly faint small stars, a few brighter ones
const stars = Array.from({ length: props.count }, () => {
  const bright = rand() < 0.08
  return {
    x: (rand() * 1200).toFixed(1),
    y: (rand() * 320).toFixed(1),
    r: (bright ? 1.3 + rand() * 0.9 : 0.4 + rand() * 0.8).toFixed(2),
    o: (bright ? 0.75 + rand() * 0.25 : 0.25 + rand() * 0.45).toFixed(2),
  }
})
</script>

<style scoped>
.star-field {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
  /* Keep the text side calm: stars fade in towards the right edge */
  -webkit-mask-image: linear-gradient(100deg, rgba(0, 0, 0, 0.18) 0%, rgba(0, 0, 0, 0.18) 50%, #000 80%);
  mask-image: linear-gradient(100deg, rgba(0, 0, 0, 0.18) 0%, rgba(0, 0, 0, 0.18) 50%, #000 80%);
}
</style>
