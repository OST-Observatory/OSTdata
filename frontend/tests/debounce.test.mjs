// Debounce of the search fields (replaces lodash.debounce)
import assert from 'node:assert/strict'
import test from 'node:test'

import { debounce } from '../src/utils/debounce.js'

test('runs once after the last call, with its arguments', (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const calls = []
  const fn = debounce((...args) => calls.push(args), 300)
  fn('a')
  t.mock.timers.tick(200)
  fn('b')
  t.mock.timers.tick(299)
  assert.deepEqual(calls, [])
  t.mock.timers.tick(1)
  assert.deepEqual(calls, [['b']])
  fn('c')
  t.mock.timers.tick(300)
  assert.deepEqual(calls, [['b'], ['c']])
})

test('cancel drops the pending call', (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let n = 0
  const fn = debounce(() => n++, 100)
  fn()
  fn.cancel()
  t.mock.timers.tick(200)
  assert.equal(n, 0)
})
