<template>
  <v-app>
    <a href="#main-content" class="skip-link">Skip to content</a>
    <v-app-bar
      app
      class="app-bar"
      color="chrome"
      elevation="1"
      fixed
      height="64"
    >
      <v-app-bar-title class="text-title-large font-weight-bold on-chrome app-title-fixed">
        <router-link to="/" class="text-decoration-none on-chrome" style="color: inherit;">
          OST Data Archive
        </router-link>
      </v-app-bar-title>

      <!-- Main areas with icon and text -->
      <nav v-if="!compactNav" class="primary-nav ml-4" aria-label="Primary">
        <v-btn
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          variant="text"
          :prepend-icon="item.icon"
          class="nav-link on-chrome"
          :class="{ 'nav-link--active': isActive(item.to) }"
          :aria-current="isActive(item.to) ? 'page' : undefined"
          @mouseenter="prefetchRoute(item.to)"
        >{{ item.title }}</v-btn>
      </nav>
      <v-spacer></v-spacer>

      <!-- Global search (the home page has its own, larger search field) -->
      <form v-if="searchInline && route.path !== '/'" class="app-search mr-3" role="search" @submit.prevent="submitGlobalSearch">
        <v-text-field
          ref="globalSearchField"
          v-model="globalQuery"
          density="compact"
          variant="solo"
          flat
          hide-details
          single-line
          clearable
          prepend-inner-icon="mdi-magnify"
          :placeholder="display.xlAndUp.value ? 'Search objects or coordinates' : 'Search objects…'"
          aria-label="Search objects, aliases or coordinates"
          class="app-search-field"
        >
          <template #append-inner>
            <kbd v-if="!globalQuery" class="app-search-kbd" aria-hidden="true">/</kbd>
          </template>
        </v-text-field>
      </form>
      <v-btn v-if="!searchInline" icon variant="text" class="on-chrome" aria-label="Search" @click="goToSearch">
        <v-icon>mdi-magnify</v-icon>
        <v-tooltip activator="parent" location="bottom">Search (/)</v-tooltip>
      </v-btn>

      <!-- Account menu: tools, admin, theme, password, log out -->
      <template v-if="!compactNav">
        <v-menu v-if="isAuthenticated" v-model="accountMenuOpen" location="bottom end" offset="8">
          <template #activator="{ props }">
            <v-btn v-bind="props" icon variant="text" class="on-chrome" aria-label="Account menu" :aria-expanded="accountMenuOpen ? 'true' : 'false'">
              <v-avatar size="34" class="account-avatar">{{ userInitial }}</v-avatar>
            </v-btn>
          </template>
          <v-list class="nav-menu account-menu" density="comfortable" min-width="240">
            <v-list-item :title="username" subtitle="Signed in" prepend-icon="mdi-account-circle" class="account-menu-head" />
            <v-divider class="my-1" />
            <template v-if="canAccessAdmin">
              <v-list-item to="/admin" prepend-icon="mdi-shield-account" title="Admin" :active="isActive('/admin')" />
              <v-divider class="my-1" />
            </template>
            <v-list-item :prepend-icon="themeToggleIcon" :title="themeToggleTooltip" @click="toggleTheme" />
            <v-list-item to="/change-password" prepend-icon="mdi-key-variant" title="Change password" />
            <v-list-item prepend-icon="mdi-logout" title="Log out" @click="logout" />
          </v-list>
        </v-menu>
        <template v-else>
          <v-btn icon variant="text" class="on-chrome" :aria-label="themeToggleAriaLabel" @click="toggleTheme">
            <v-icon>{{ themeToggleIcon }}</v-icon>
            <v-tooltip activator="parent" location="bottom">{{ themeToggleTooltip }}</v-tooltip>
          </v-btn>
          <v-btn :to="loginTarget" variant="tonal" prepend-icon="mdi-login" class="on-chrome login-btn ml-1">Log in</v-btn>
        </template>
      </template>

      <!-- Compact menu below md -->
      <v-menu v-if="compactNav" location="bottom end">
        <template #activator="{ props }">
          <v-btn icon v-bind="props" variant="text" class="on-chrome" aria-label="Open menu">
            <v-icon>mdi-menu</v-icon>
          </v-btn>
        </template>
        <v-list class="nav-menu" density="comfortable" min-width="240">
          <v-list-item to="/" prepend-icon="mdi-home" title="Home" :active="route.path === '/'" />
          <v-list-item v-for="item in navItems" :key="item.to" :to="item.to" :prepend-icon="item.icon" :title="item.label" :active="isActive(item.to)" />
          <v-list-item v-if="canAccessAdmin" to="/admin" prepend-icon="mdi-shield-account" title="Admin" :active="isActive('/admin')" />
          <v-divider class="my-1" />
          <v-list-item :prepend-icon="themeToggleIcon" :title="themeToggleTooltip" @click="toggleTheme" />
          <template v-if="isAuthenticated">
            <v-list-item to="/change-password" prepend-icon="mdi-key-variant" title="Change password" />
            <v-list-item prepend-icon="mdi-logout" title="Log out" @click="logout" />
          </template>
          <v-list-item v-else :to="loginTarget" prepend-icon="mdi-login" title="Log in" />
        </v-list>
      </v-menu>
    </v-app-bar>

    <v-main class="main-content" id="main-content" tabindex="-1">
      <v-container>
        <v-alert
          v-if="banner.enabled && banner.message"
          :type="banner.level"
          class="mb-4"
          variant="tonal"
        >
          {{ banner.message }}
        </v-alert>
        <!-- Breadcrumbs on detail pages only (on list pages they would just repeat the page title) -->
        <v-breadcrumbs :items="isMobile ? breadcrumbsDisplayMobile : breadcrumbsDisplay" class="page-breadcrumbs" v-if="breadcrumbsDisplay.length > 1" aria-label="Breadcrumbs">
          <template #item="{ item }">
            <v-tooltip location="bottom" :text="(item as any).full">
              <template #activator="{ props }">
                <v-breadcrumbs-item v-bind="props" :to="item.to" :disabled="item.disabled" :aria-current="item.disabled ? 'page' : undefined">
                  {{ item.title }}
                </v-breadcrumbs-item>
              </template>
            </v-tooltip>
          </template>
          <template #divider>
            <v-icon icon="mdi-chevron-right"></v-icon>
          </template>
        </v-breadcrumbs>
        <v-alert
          v-for="message in messages"
          :key="message.id"
          :type="message.type"
          :text="message.text"
          class="mb-4"
          variant="tonal"
        ></v-alert>
        
        <slot></slot>
      </v-container>
    </v-main>

    <v-footer class="footer" :class="{ 'footer-visible': isFooterVisible }">
      <v-row class="justify-center" no-gutters>
        <v-col class="text-center" cols="12">
          <div class="text-body-small footer-text">
            <span class="me-2">contact: ost-observatory (at) astro.physik.uni-potsdam.de</span>
            <span class="mx-2">•</span>
            <a href="https://github.com/OST-Observatory/ostdata" target="_blank" rel="noopener noreferrer" class="footer-link">
              source code
            </a>
            <span class="mx-2">•</span>
            <a href="/static/datenschutz.html#en-data-archive" class="footer-link">privacy</a>
            <span class="mx-2">•</span>
            <a href="/static/impressum.html" class="footer-link">legal notice (Impressum)</a>
          </div>
        </v-col>
      </v-row>
    </v-footer>
    <!-- Global notifications -->
    <div class="notify-stack" aria-live="polite" aria-atomic="true">
      <v-snackbar
        v-for="n in notify.notifications"
        :key="n.id"
        v-model="n.visible"
        :timeout="n.timeout"
        :color="n.type"
        location="bottom right"
        class="mb-2"
      >
        {{ n.text }}
        <template #actions>
          <v-btn variant="text" @click="notify.dismiss(n.id)" aria-label="Dismiss">Close</v-btn>
        </template>
      </v-snackbar>
    </div>

    <!-- Sky view of plate-solved files (one shared Aladin Lite instance) -->
    <SkyViewDialog />
    <ConfirmDialog />

    <!-- Route change live announcer -->
    <div class="sr-only" aria-live="polite" aria-atomic="true">{{ documentTitle }}</div>
  </v-app>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
// @ts-ignore - allow JS store import in TS SFC
import { useAuthStore } from '@/store/auth'
import { useTheme, useDisplay } from 'vuetify'
// @ts-ignore
import { useNotifyStore } from '@/store/notify'
import SkyViewDialog from '@/components/datafiles/SkyViewDialog.vue'
import ConfirmDialog from '@/components/ui/ConfirmDialog.vue'
// @ts-ignore - JS module in TS SFC
import { api } from '@/services/api'

const authStore = useAuthStore()
const isAuthenticated = computed(() => authStore.isAuthenticated)
const username = computed(() => authStore.username)
const canAccessAdmin = computed(() => authStore.canAccessAdmin)
type UiMessage = { id: string | number; type: 'info' | 'success' | 'warning' | 'error'; text: string }
const messages = ref<UiMessage[]>([])
const isFooterVisible = ref(false)
const route = useRoute()
const router = useRouter()
const vuetifyTheme = useTheme()
const notify = useNotifyStore()
const isDark = computed(() => vuetifyTheme.global.current.value.dark)
/** Icon/label for the theme to switch *to*, not the active theme. */
const themeToggleIcon = computed(() =>
  isDark.value ? 'mdi-white-balance-sunny' : 'mdi-weather-night',
)
const themeToggleTooltip = computed(() =>
  isDark.value ? 'Switch to light theme' : 'Switch to dark theme',
)
const themeToggleAriaLabel = computed(() => themeToggleTooltip.value)
const accountMenuOpen = ref(false)
// On the login page itself keep its target instead of nesting /login?next=/login?next=...
const loginTarget = computed(() =>
  route.path === '/login' ? route.fullPath : { path: '/login', query: { next: route.fullPath } },
)
const documentTitle = computed(() => document?.title || 'OST Data Archive')
const prefetchRoute = async (path: string) => {
  try {
    if (path === '/') {
      await import('../../views/Home.vue')
    } else if (path === '/objects') {
      await import('../../views/Objects.vue')
    } else if (path === '/observation-runs') {
      await import('../../views/ObservationRuns.vue')
    } else if (path === '/tags') {
      await import('../../views/Tags.vue')
    } else if (path === '/datafiles') {
      await import('../../views/DataFilesView.vue')
    } else if (path === '/dark-finder') {
      await import('../../views/DarkFinder.vue')
    } else if (path === '/admin') {
      await import('../../views/Admin.vue')
    }
  } catch {}
}
const toggleTheme = () => {
  const newName = isDark.value ? 'ostdata' : 'dark'
  ;(vuetifyTheme as any).change(newName)
  try { localStorage.setItem('theme', newName) } catch {}
}
const display = useDisplay()
const isMobile = computed(() => display.mdAndDown.value)
// Text navigation + search need about 800px (project "lg" threshold); below that the app bar shows a menu button
const compactNav = computed(() => display.mdAndDown.value)
// The inline search field only gets enough room from 1024px; below that a search icon leads to the home search
const searchInline = computed(() => display.width.value >= 1024)

type NavItem = { to: string; title: string; label: string; icon: string }
const navItems = computed<NavItem[]>(() => [
  { to: '/observation-runs', title: 'Runs', label: 'Observation Runs', icon: 'mdi-telescope' },
  { to: '/objects', title: 'Objects', label: 'Objects', icon: 'mdi-creation' },
  { to: '/datafiles', title: 'Files', label: 'Data Files', icon: 'mdi-file-document-multiple' },
  { to: '/tags', title: 'Tags', label: 'Tags', icon: 'mdi-tag-outline' },
  // The dark finder requires a login (route meta requiresAuth)
  ...(isAuthenticated.value
    ? [{ to: '/dark-finder', title: 'Dark Finder', label: 'Dark Frame Finder', icon: 'mdi-image-filter-black-white' }]
    : []),
])
const userInitial = computed(() => (String(username.value || '?').trim()[0] || '?').toUpperCase())

// Global search: runs the home page search (/?q=...), which handles names, aliases and coordinates
const globalQuery = ref('')
const globalSearchField = ref<any>(null)
const submitGlobalSearch = () => {
  const q = String(globalQuery.value || '').trim()
  if (!q) return
  router.push({ path: '/', query: { q } })
  globalQuery.value = ''
}
const goToSearch = async () => {
  if (route.path !== '/') {
    await router.push('/')
    await nextTick()
  }
  focusSearch()
}
const focusSearch = () => {
  const el = route.path === '/'
    ? (document.querySelector('.home-search-field input') as HTMLInputElement | null)
    : (globalSearchField.value?.$el?.querySelector('input') as HTMLInputElement | null)
  el?.focus()
}
// "/" or Ctrl/Cmd+K focuses the search field (not while typing in another field)
const onSearchShortcut = (e: KeyboardEvent) => {
  const target = e.target as HTMLElement | null
  const typing = !!target && (target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName))
  const ctrlK = (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k'
  if (ctrlK || (e.key === '/' && !typing && !e.ctrlKey && !e.metaKey && !e.altKey)) {
    e.preventDefault()
    if (searchInline.value || route.path === '/') focusSearch()
    else goToSearch()
  }
}
onMounted(() => window.addEventListener('keydown', onSearchShortcut))
onUnmounted(() => window.removeEventListener('keydown', onSearchShortcut))

// Site-wide banner (public)
type Banner = { enabled: boolean; message: string; level: 'info' | 'success' | 'warning' | 'error' }
const banner = ref<Banner>({ enabled: false, message: '', level: 'warning' })
const BANNER_POLL_MS = 60000
let bannerInterval: ReturnType<typeof setInterval> | null = null

const fetchBanner = async () => {
  try {
    const b = await api.getBanner()
    banner.value = {
      enabled: !!b?.enabled,
      message: String(b?.message || ''),
      level: (['info','success','warning','error'].includes(b?.level) ? b.level : 'warning') as Banner['level'],
    }
  } catch {}
}

const clearBannerPoll = () => {
  if (bannerInterval !== null) {
    clearInterval(bannerInterval)
    bannerInterval = null
  }
}

/** Poll only while tab is visible (saves server/log noise from background tabs). */
const startBannerPollIfVisible = () => {
  clearBannerPoll()
  if (typeof document !== 'undefined' && document.visibilityState === 'visible') {
    bannerInterval = setInterval(fetchBanner, BANNER_POLL_MS)
  }
}

const onBannerVisibilityChange = () => {
  if (typeof document === 'undefined') return
  if (document.visibilityState === 'visible') {
    fetchBanner()
    startBannerPollIfVisible()
  } else {
    clearBannerPoll()
  }
}

// Dynamic titles for detail routes
const dynamicDetailTitle = ref<string>('')
const dynamicObjectTitle = ref<string>('')
let lastFetchedKey = ''

const deriveDateFromName = (name: string | undefined | null) => {
  if (!name) return ''
  const n = String(name)
  if (/^\d{8}/.test(n)) {
    return `${n.slice(0, 4)}-${n.slice(4, 6)}-${n.slice(6, 8)}`
  }
  return ''
}

const refreshDynamicTitle = async () => {
  // Only for observation run detail: /observation-runs/:id
  const segs = route.path.split('/').filter(Boolean)
  if (segs.length >= 2 && segs[0] === 'observation-runs') {
    const id = segs[1]
    const key = `run:${id}`
    if (key === lastFetchedKey) return
    lastFetchedKey = key
    try {
      const run = await api.getObservationRun(id)
      const dateFromName = deriveDateFromName(run?.name)
      dynamicDetailTitle.value = dateFromName || (run?.name || id)
    } catch {
      dynamicDetailTitle.value = id
    }
    dynamicObjectTitle.value = ''
  } else if (segs.length >= 2 && segs[0] === 'objects') {
    const id = segs[1]
    const key = `obj:${id}`
    if (key === lastFetchedKey) return
    lastFetchedKey = key
    try {
      const obj = await api.getObject(id)
      dynamicObjectTitle.value = obj?.name || id
    } catch {
      dynamicObjectTitle.value = id
    }
    dynamicDetailTitle.value = ''
  } else {
    dynamicDetailTitle.value = ''
    dynamicObjectTitle.value = ''
    lastFetchedKey = ''
  }
}

// Update on navigation
watch(() => route.path, () => {
  refreshDynamicTitle()
}, { immediate: true })

type Crumb = { title: string; full: string; to?: string; disabled?: boolean }

const buildCrumbs = (): Crumb[] => {
  const items: Crumb[] = []
  // Simple mapping of known routes
  const nameMap: Record<string, string> = {
    '/': 'Home',
    '/objects': 'Objects',
    '/observation-runs': 'Observation Runs',
    '/tags': 'Tags',
    '/dark-finder': 'Dark Frame Finder',
  }
  const segments = route.path.split('/').filter(Boolean)
  let acc = ''
  segments.forEach((seg, idx) => {
    acc += '/' + seg
    const last = idx === segments.length - 1
    let baseTitle = nameMap['/' + seg] || nameMap[acc] || seg.replace(/-/g, ' ')
    // Use dynamic titles for detail segments
    if (segments[0] === 'observation-runs' && idx === segments.length - 1) {
      if (dynamicDetailTitle.value) baseTitle = dynamicDetailTitle.value
    }
    if (segments[0] === 'objects' && idx === segments.length - 1) {
      if (dynamicObjectTitle.value) baseTitle = dynamicObjectTitle.value
    }
    // full should be the full readable title for tooltip, not the path
    items.push({ title: baseTitle, full: baseTitle, to: last ? undefined : acc, disabled: last })
  })
  return items
}

const truncateMiddle = (s: string, max = 22) => {
  if (!s) return s
  if (s.length <= max) return s
  const head = Math.ceil((max - 1) / 2)
  const tail = Math.floor((max - 1) / 2)
  return s.slice(0, head) + '…' + s.slice(-tail)
}

const breadcrumbsDisplay = computed<Crumb[]>(() => {
  const items = buildCrumbs()
  return items.map(it => ({ ...it, title: truncateMiddle(it.title, 28) }))
})

const breadcrumbsDisplayMobile = computed<Crumb[]>(() => {
  const items = buildCrumbs()
  return items.map(it => ({ ...it, title: truncateMiddle(it.title, 18) }))
})

// Debug mode is always true for now
const isDevelopment = computed(() => true)

const checkScroll = () => {
  const scrollPosition = window.scrollY + window.innerHeight
  const documentHeight = document.documentElement.scrollHeight
  isFooterVisible.value = scrollPosition >= documentHeight - 100
}

onMounted(async () => {
  // Apply persisted theme if available
  try {
    const saved = localStorage.getItem('theme')
    if (saved === 'ostdata' || saved === 'dark') {
      ;(vuetifyTheme as any).change(saved)
    } else {
      // Fallback to system preference
      const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches
      ;(vuetifyTheme as any).change(prefersDark ? 'dark' : 'ostdata')
    }
  } catch {}
  window.addEventListener('scroll', checkScroll)
  checkScroll() // Initial check
  
  // Check authentication status on mount
  await authStore.checkAuth()
  // Banner: initial fetch; poll every 60s only while tab is visible
  if (typeof document !== 'undefined' && document.visibilityState === 'visible') {
    fetchBanner()
    startBannerPollIfVisible()
  }
  document.addEventListener('visibilitychange', onBannerVisibilityChange)
})

onUnmounted(() => {
  window.removeEventListener('scroll', checkScroll)
  document.removeEventListener('visibilitychange', onBannerVisibilityChange)
  clearBannerPoll()
})

const logout = async () => {
  await authStore.logout()
  try { notify.info('Logged out') } catch {}
}

// Helpers
const isActive = (base: string) => {
  return route.path === base || route.path.startsWith(base + '/')
}
</script>

<style scoped>
/* Night-sky gradient like the start page header (same in both themes), slightly translucent: content
   scrolling underneath shows through blurred. Darkest on the left behind the title, a soft glow on
   the right; white text stays above 4.5:1 (WCAG AA) on the lightest part over a white card. */
.app-bar {
  background-color: transparent !important;
  background-image:
    radial-gradient(ellipse 40% 140% at 85% 0%, rgba(102, 189, 234, 0.16), transparent 70%),
    linear-gradient(90deg, rgba(13, 34, 56, 0.92) 0%, rgba(22, 55, 89, 0.92) 55%, rgba(30, 76, 118, 0.92) 100%) !important;
  -webkit-backdrop-filter: blur(12px) saturate(1.4);
  backdrop-filter: blur(12px) saturate(1.4);
  box-shadow: none !important;
}

/* Ensure Vuetify toolbar content inside app bar has right padding */
.app-bar :deep(.v-toolbar__content) {
  padding-right: 8px !important;
}

.main-content {
  background-color: rgb(var(--v-theme-background));
  min-height: calc(100vh - 64px);
  padding-top: 64px;
}

/* Light theme: a soft blue glow below the app bar and a very fine grain, so the page background is
   not a flat area (the noise tile is an inline SVG, ~9 % alpha; the dark theme has its own gradient) */
.v-theme--ostdata .main-content {
  background:
    radial-gradient(ellipse 80% 340px at 50% 0, rgba(var(--v-theme-primary), 0.08), transparent 70%),
    url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='180' height='180'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='2' stitchTiles='stitch'/%3E%3CfeColorMatrix values='0 0 0 0 0.12 0 0 0 0 0.22 0 0 0 0 0.38 0 0 0 0.09 0'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E") 0 0 / 180px 180px,
    rgb(var(--v-theme-background));
}

/* Same night-sky gradient as the app bar (both themes), so bar and footer frame the page alike;
   the links stay above 4.5:1 on the lightest part */
.footer {
  background:
    radial-gradient(ellipse 40% 140% at 85% 100%, rgba(102, 189, 234, 0.12), transparent 70%),
    linear-gradient(90deg, #0d2238 0%, #163759 55%, #1e4c76 100%);
  color: rgb(var(--v-theme-on-chrome));
  border-top: 1px solid rgba(102, 189, 234, 0.18);
  padding: 16px 0;
  transition: opacity 0.3s;
  opacity: 0;
}

.footer-visible {
  opacity: 1;
}

.footer-text {
  color: rgb(var(--v-theme-on-chrome));
  font-size: 0.75rem !important;
  line-height: 1.2;
}

.footer-link {
  color: rgb(var(--v-theme-primary-light));
  text-decoration: none;
  transition: color 0.2s;
}

.footer-link:hover {
  color: rgb(var(--v-theme-on-chrome));
  text-decoration: underline;
}

.nav-menu {
  background-color: rgb(var(--v-theme-surface));
  border-radius: 8px;
  box-shadow: var(--v-theme-app-bar-shadow);
}

.nav-item {
  transition: background-color 0.2s;
}

.nav-item:hover {
  background-color: rgba(var(--v-theme-primary), var(--v-theme-hover-opacity));
}

/* Icons and text in the app bar on the chrome background */
.on-chrome :deep(.v-icon) {
  color: rgb(var(--v-theme-on-chrome)) !important;
}

/* Main areas: text buttons; the active one gets a filled pill */
.primary-nav {
  display: flex;
  align-items: center;
  gap: 4px;
}

.nav-link {
  color: rgb(var(--v-theme-on-chrome)) !important;
  font-size: 0.9375rem;
  font-weight: 500;
  letter-spacing: 0;
  border-radius: 999px;
  padding-inline: 14px;
  opacity: 0.88;
}

.nav-link:hover,
.nav-link:focus-visible {
  opacity: 1;
  background-color: rgba(var(--v-theme-on-chrome), 0.1);
}

.nav-link--active {
  opacity: 1;
  background-color: rgba(var(--v-theme-on-chrome), 0.18);
}

/* Hide Vuetify's own active overlay, the pill above marks the active area */
.nav-link :deep(.v-btn__overlay) {
  opacity: 0 !important;
}

a {
  color: rgb(var(--v-theme-primary));
  text-decoration: none;
  transition: color 0.2s;
}

a:hover {
  color: rgb(var(--v-theme-primary-dark));
}

/* Keep title from expanding so breadcrumbs sit immediately next to it */
/* Keep the title at its width */
.app-title-fixed {
  flex: 0 0 auto !important;
}

/* Global search field on the chrome background */
.app-search {
  width: 300px;
  max-width: 32vw;
}

.app-search-field :deep(.v-field) {
  background-color: rgba(var(--v-theme-on-chrome), 0.14) !important;
  color: rgb(var(--v-theme-on-chrome));
  border-radius: 999px;
  box-shadow: none;
}

.app-search-field :deep(.v-field--focused) {
  background-color: rgba(var(--v-theme-on-chrome), 0.22) !important;
  box-shadow: 0 0 0 2px rgba(var(--v-theme-on-chrome), 0.5);
}

.app-search-field :deep(input::placeholder) {
  color: rgb(var(--v-theme-on-chrome));
  opacity: 0.75;
}

.app-search-field :deep(.v-icon) {
  color: rgb(var(--v-theme-on-chrome)) !important;
  opacity: 0.85;
}

.app-search-kbd {
  font: 500 0.75rem/1 inherit;
  padding: 3px 7px;
  border-radius: 4px;
  border: 1px solid rgba(var(--v-theme-on-chrome), 0.4);
  color: rgb(var(--v-theme-on-chrome));
  opacity: 0.8;
}

.account-avatar {
  background-color: rgba(var(--v-theme-on-chrome), 0.2);
  color: rgb(var(--v-theme-on-chrome));
  font-weight: 600;
  font-size: 0.95rem;
}

.login-btn {
  color: rgb(var(--v-theme-on-chrome)) !important;
}

.account-menu-head :deep(.v-list-item-title) {
  font-weight: 600;
}

/* Skip link for keyboard users: out of the layout flow (it used to push every page down by its
   line height behind the app bar) and only visible while focused */
.skip-link {
  position: absolute;
  top: 8px;
  left: 8px;
  z-index: 2000;
  padding: 8px 16px;
  border-radius: 8px;
  background: rgb(var(--v-theme-surface));
  color: rgb(var(--v-theme-primary));
  font-weight: 600;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.2);
  transform: translateY(-200%);
}

.skip-link:focus,
.skip-link:focus-visible {
  transform: none;
  outline: 2px solid rgb(var(--v-theme-primary));
  outline-offset: 2px;
}

/* Breadcrumbs above the page title (detail pages) */
.page-breadcrumbs {
  /* 12px + 4px item padding = 16px, flush with the page heading below */
  padding: 0 12px;
  min-height: 32px;
  /* Pull the trail up into the container padding and the heading up to it, so detail
     page headings sit about as high as list page headings */
  margin-top: -12px;
  margin-bottom: -10px;
}

/* Router links inside the menus would otherwise pick up the global link colour */
.nav-menu a.v-list-item:not(.v-list-item--active) {
  color: rgb(var(--v-theme-on-surface));
}

@media (max-width: 1279.98px) {
  .nav-link {
    padding-inline: 10px;
  }
  .app-search {
    width: 220px;
  }
}

</style>
