import { expect, test } from 'vitest'
import type { Kind } from '../../shared/protocol'
import atlas from '../assets/atlas.json'
import { clips, fit, logo, nearest } from './sprites'

test.each([1, 1.25, 1.5, 1.75, 2, 2.5, 3])('at %f times the size, every art pixel is as large as the others', (ratio) => {
  const { columns, rows, unit, left, top } = fit(380, 144, ratio)
  expect(unit * ratio).toBeCloseTo(Math.round(unit * ratio))
  expect(left * ratio).toBeCloseTo(Math.round(left * ratio))
  // The whole room is covered, with next to nothing to spare.
  expect(left).toBeLessThanOrEqual(0)
  expect(left + columns * unit).toBeGreaterThanOrEqual(380 - 0.1)
  expect(columns * unit).toBeLessThan(380 + 2 * unit)
  expect(top + rows * unit).toBeCloseTo(144)
  expect(rows * unit).toBeGreaterThanOrEqual(144 - 0.1)
})

test('halves go to the even neighbour', () => {
  expect([0.4, 0.5, 0.6, 1.5, 2.5, -0.4, -1.5].map(nearest)).toEqual([0, 0, 1, 2, 2, 0, -2])
})

test('every picture is on the sheet', () => {
  const cat = Object.values(clips).flat().flatMap(({ back, front = back }) => [back, front])
  const numbers: number[] = [...cat, ...Object.values(atlas.sprites).flat()]
  for (const number of numbers) expect(atlas.frames[number]).toHaveLength(6)
  const kinds: Kind[] = ['pdf', 'doc', 'sheet', 'slides', 'image', 'archive', 'text', 'code', 'audio', 'video', 'app', 'other']
  for (const kind of kinds) expect(logo(kind)).toMatchObject({ width: 17, height: 19 })
})
