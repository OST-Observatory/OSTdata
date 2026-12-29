// Footer text of the paginated tables
import assert from 'node:assert/strict'
import test from 'node:test'

import { formatPaginationInfo } from '../src/utils/pagination.js'

test('empty result says "0 items" instead of "1-0 of 0"', () => {
  assert.equal(formatPaginationInfo(1, 25, 0), '0 items')
  assert.equal(formatPaginationInfo(1, -1, 0), '0 items')
})

test('page ranges', () => {
  assert.equal(formatPaginationInfo(1, 25, 112), '1-25 of 112')
  assert.equal(formatPaginationInfo(5, 25, 112), '101-112 of 112')
  assert.equal(formatPaginationInfo(1, -1, 112), 'Showing all 112 items')
})
