/**
 * Text for comparing a search with names (e.g. runs, objects): copied text often carries invisible or
 * look-alike characters that made autocomplete fields show no match although the name was right:
 * surrounding spaces, tabs and line breaks from table cells, non-breaking spaces, zero-width characters
 * and typographic dashes (‐ ‑ – — −) instead of '-'.
 */
export function normalizeSearchText(text) {
  return String(text ?? '')
    .normalize('NFKC')
    .replace(/[​-‍⁠﻿]/g, '')
    .replace(/[‐-―−]/g, '-')
    .replace(/\s+/g, ' ')
    .trim()
    .toLowerCase()
}

/** custom-filter for v-autocomplete: the item title contains the search (normalized on both sides). */
export function searchFilter(value, query) {
  const search = normalizeSearchText(query)
  return !search || normalizeSearchText(value).includes(search)
}
