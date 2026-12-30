// SVG icons (src/plugins/mdi-svg-icons.ts): every "mdi-..." name in src/ and every icon of Vuetify's own
// components must be in the generated table, else it renders as an empty icon.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import { OUTPUT, allIconNames, exportName } from '../scripts/generate-mdi-icons.mjs'

const generated = readFileSync(OUTPUT, 'utf8')
const tableNames = [...generated.matchAll(/^ {2}'(mdi-[a-z0-9-]+)': /gm)].map((m) => m[1])

test('generated table is up to date (node scripts/generate-mdi-icons.mjs)', async () => {
  assert.deepEqual(tableNames, await allIconNames())
})

test('icons exist in @mdi/js with the expected export name', async () => {
  const mdi = await import('@mdi/js')
  for (const name of tableNames) assert.ok(mdi[exportName(name)], name)
  assert.equal(exportName('mdi-account-circle'), 'mdiAccountCircle')
  assert.equal(exportName('mdi-numeric-1-box'), 'mdiNumeric1Box')
})

test("Vuetify's component icons are covered (checkbox, sort, pagination, close)", async () => {
  for (const name of ['mdi-checkbox-marked', 'mdi-checkbox-blank-outline', 'mdi-arrow-up', 'mdi-chevron-left', 'mdi-close']) {
    assert.ok(tableNames.includes(name), name)
  }
})
