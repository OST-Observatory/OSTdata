// Galactic coordinates shown on the object page, checked against astropy (SkyCoord(...).galactic).
import assert from 'node:assert/strict'
import test from 'node:test'

import { equatorialToGalactic } from '../src/utils/coordinates.js'

test('equatorial to galactic matches astropy', () => {
  for (const [ra, dec, l, b] of [
    [10.68470833, 41.26875, 121.17433, -21.57331], // M 31
    [266.40499, -28.93617, 0.00001, 0.0],           // Sgr A* (galactic centre, l wraps at 0/360)
    [186.07696, 26.09858, 221.0372, 83.85014],      // 13 Com
    [83.82208, -5.39111, 209.01374, -19.3816],      // M 42
  ]) {
    const g = equatorialToGalactic(ra, dec)
    const dl = Math.abs(((g.l - l + 540) % 360) - 180)
    assert.ok(dl < 0.01, `l ${g.l} vs ${l}`)
    assert.ok(Math.abs(g.b - b) < 0.01, `b ${g.b} vs ${b}`)
  }
})
