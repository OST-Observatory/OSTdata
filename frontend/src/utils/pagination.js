// Shared "Items per page" options for all paginated tables.
// The value -1 means "All".
export const ITEMS_PER_PAGE_OPTIONS = [
  { title: '10', value: 10 },
  { title: '25', value: 25 },
  { title: '50', value: 50 },
  { title: '100', value: 100 },
  { title: '500', value: 500 },
  { title: '1000', value: 1000 },
  { title: 'All', value: -1 },
]

// Default rows per page; 25 fills a typical desktop screen without much empty space below the table
export const DEFAULT_PAGE_SIZE = 25

const PAGE_SIZE_STORAGE_PREFIX = 'ostdata.pageSize.'
const isValidPageSize = (n) => ITEMS_PER_PAGE_OPTIONS.some(o => o.value === n)

// Last "Items per page" choice of a list (per browser), so the list opens the way it was left
export function loadPageSize(listKey, fallback = DEFAULT_PAGE_SIZE) {
  try {
    const n = Number.parseInt(localStorage.getItem(PAGE_SIZE_STORAGE_PREFIX + listKey), 10)
    return isValidPageSize(n) ? n : fallback
  } catch {
    return fallback
  }
}

export function savePageSize(listKey, n) {
  try {
    if (isValidPageSize(n)) localStorage.setItem(PAGE_SIZE_STORAGE_PREFIX + listKey, String(n))
  } catch {
    /* storage unavailable (private mode): keep the default */
  }
}

// "26-50 of 112" for the table footers; "0 items" for an empty result (instead of "1-0 of 0")
export function formatPaginationInfo(page, perPage, total) {
  const n = Number(total) || 0
  if (n === 0) return '0 items'
  if (perPage === -1) return `Showing all ${n} items`
  const start = Math.min((page - 1) * perPage + 1, n)
  const end = Math.min(page * perPage, n)
  return `${start}-${end} of ${n}`
}
