// Equatorial (ICRS/J2000, degrees) -> galactic coordinates (degrees).
// North galactic pole and longitude of the north celestial pole as used by astropy's Galactic frame.
const RA_NGP = 192.85948
const DEC_NGP = 27.12825
const L_NCP = 122.93192

const rad = Math.PI / 180

export function equatorialToGalactic(raDeg, decDeg) {
  const dec = decDeg * rad
  const decNgp = DEC_NGP * rad
  const dRa = (raDeg - RA_NGP) * rad
  const sinB = Math.sin(dec) * Math.sin(decNgp) + Math.cos(dec) * Math.cos(decNgp) * Math.cos(dRa)
  const b = Math.asin(Math.min(1, Math.max(-1, sinB)))
  const y = Math.cos(dec) * Math.sin(dRa)
  const x = Math.sin(dec) * Math.cos(decNgp) - Math.cos(dec) * Math.sin(decNgp) * Math.cos(dRa)
  let l = L_NCP - Math.atan2(y, x) / rad
  l = ((l % 360) + 360) % 360
  return { l, b: b / rad }
}
