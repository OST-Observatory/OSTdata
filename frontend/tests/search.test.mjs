// Search text normalization of the autocomplete fields (pasted run and object names).
import assert from 'node:assert/strict'
import test from 'node:test'

import { normalizeSearchText, searchFilter } from '../src/utils/search.js'

test('pasted names with invisible or look-alike characters match', () => {
  const run = '2024-10-15'
  for (const pasted of [
    ' 2024-10-15\t',          // table cell with tab
    '2024-10-15\n',           // line break
    '2024‑10‑15',   // non-breaking hyphens
    '2024–10–15',   // en dashes
    '​2024-10-15﻿', // zero-width characters
    '2024-10-15 ',       // non-breaking space
  ]) {
    assert.equal(searchFilter(run, pasted), true, JSON.stringify(pasted))
  }
})

test('partial and case-insensitive search', () => {
  assert.equal(searchFilter('2018-02-08_Einstein_Tower', 'einstein'), true)
  assert.equal(searchFilter('2024-10-15', '2024-11'), false)
  assert.equal(searchFilter('2024-10-15', '   '), true)
  assert.equal(normalizeSearchText('  M   31 '), 'm 31')
})
