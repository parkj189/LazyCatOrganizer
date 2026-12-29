/** The cat's story, frame by frame, with the real sprites but without a screen. */

import { describe, expect, test } from 'vitest'
import type { Ending, Kind, Star, Waiting } from '../../shared/protocol'
import atlas from '../assets/atlas.json'
import { Choreographer, type Clips, FPS, KINDS, SKY, type Thing } from './choreographer'

const clips: Clips = atlas.cat
const sprites: Record<string, number[]> = atlas.sprites

function dice(seed: number) {
  let state = seed + 1
  return () => (state = (state * 48271) % 2147483647) / 2147483647
}

/** A choreographer that keeps a record and checks every picture. */
class Show extends Choreographer {
  /** Every clip the cat went through */
  readonly acts: string[] = []

  constructor(seed = 1) {
    super(clips, 95, dice(seed))
  }

  override tick() {
    super.tick()
    if (this.acts.at(-1) !== this.act) this.acts.push(this.act)
    for (const [sprite, index, x, y] of this.picture()) {
      if (Math.abs(x) >= 400 || y <= -400 || y >= 100) throw new Error(`${sprite} is at ${x}, ${y}`)
      if (sprite === 'confetti') continue
      const name = sprite.endsWith('shadow') ? `${sprite}_day` : sprite
      const there = Array.isArray(index)
        ? (clips[index[0]]?.[index[1]] as never)?.[index[2]] !== undefined
        : sprites[name]?.[index as number] !== undefined
      if (!there) throw new Error(`there is no ${sprite} ${JSON.stringify(index)}`)
    }
  }

  get act(): string {
    return (this.picture().find(([sprite]) => sprite === 'cat')![1] as readonly [string, ...unknown[]])[0]
  }

  run(frames: number) {
    for (let i = 0; i < frames; i++) this.tick()
    return this
  }

  until(condition: () => unknown, limit = 600) {
    for (let i = 0; i < limit; i++) {
      if (condition()) return i
      this.tick()
    }
    throw new Error(`never happened; the cat did ${this.acts.slice(-6)}`)
  }

  things(name: string): Thing[] {
    return this.picture().filter(([sprite]) => sprite.startsWith(name))
  }

  get logos() {
    return this.things('file_')
  }

  scene(star: [id: number, kind: Kind, ready: boolean] | null, waiting: [number, Kind][] = [], asleep = false) {
    const file: Star | null = star && { id: star[0], kind: star[1], ready: star[2] }
    this.setScene(file, waiting.map(([id, kind]): Waiting => ({ id, kind })), asleep)
  }
}

const xs = (things: Thing[]) => things.map(([, , x]) => x)

test('logos fly overhead while there is nothing to do', () => {
  const show = new Show().run(20)
  expect(show.acts).toEqual(['sit'])
  const before = xs(show.logos)
  expect(before).toHaveLength(3)
  for (let i = 0; i < 40 * FPS; i++) {
    show.tick()
    expect(show.logos.every(([, , , y]) => SKY - 10 < y && y < SKY + 6)).toBe(true)
  }
  expect(show.acts.filter((act) => !act.startsWith('swipe')).slice(-2)).toEqual(['sit_up', 'lie']) // it lay down in the meantime
  expect(xs(show.logos)).not.toEqual(before)
})

test('once in a while it swings at a logo that flies by, and misses', () => {
  const sides = new Set<string>()
  for (let seed = 0; seed < 12; seed++) {
    const show = new Show(seed).run(26 * FPS)
    const swipes = show.acts.filter((act) => act.startsWith('swipe'))
    expect(swipes.length).toBeLessThanOrEqual(2)
    swipes.forEach((swipe) => sides.add(swipe))
    show.run(10 * 60 * FPS)
    expect(show.logos).toHaveLength(3)
    const places = xs(show.logos).sort((a, b) => a - b)
    expect(places.slice(1).every((x, i) => x - places[i]! > 15)).toBe(true) // still not on top of each other
  }
  expect([...sides].sort()).toEqual(['swipe_left', 'swipe_right'])
})

test('a new file is more important than a swipe', () => {
  const show = new Show()
  show.until(() => show.act.startsWith('swipe'))
  show.scene([1, 'video', false])
  show.run(2)
  expect(show.act).toBe('sit')
  show.until(() => show.act === 'roll', 5 * FPS)
})

test('the whole story', () => {
  const show = new Show().run(10)
  show.scene([1, 'pdf', false])
  show.until(() => show.act === 'catch')
  show.until(() => show.act === 'roll')
  expect(show.things('ball_pdf')).toHaveLength(1)
  expect(show.logos).toEqual([])
  const places = new Set<number>()
  for (let i = 0; i < 5 * FPS; i++) {
    show.tick() // it keeps rolling for as long as it takes
    expect(show.act).toBe('roll')
    places.add(show.things('ball_pdf')[0]![2])
  }
  expect(Math.min(...places)).toBeLessThan(-8) // to both sides
  expect(Math.max(...places)).toBeGreaterThan(8)
  expect(show.things('goal_')).toEqual([])
  show.scene([1, 'pdf', true])
  show.until(() => show.act === 'hold', 2 * FPS)
  expect(Math.abs(show.things('ball_pdf')[0]![2])).toBeLessThanOrEqual(2) // stopped in the middle
  show.run(FPS)
  expect(show.things('goal_front')).toHaveLength(1)
  show.finish(1, 'goal')
  show.scene(null)
  show.until(() => show.things('goal_banner').length, 4 * FPS)
  show.until(() => !show.things('goal_front').length)
  expect(show.acts).toEqual(['sit', 'catch', 'crumple', 'roll', 'hold', 'kick', 'cheer', 'sit'])
  show.run(15 * FPS)
  expect(show.things('ball_')).toEqual([])
  expect(show.logos).toHaveLength(3)
})

test.each<Ending>(['away', 'gone'])('a file that is not filed: %s', (how) => {
  const show = new Show()
  show.scene([1, 'doc', true])
  show.until(() => show.act === 'hold')
  show.finish(1, how)
  show.scene(null)
  show.run(2)
  expect(show.things('ball_')).toEqual([])
  expect(show.things('file_doc')).toHaveLength(how === 'away' ? 1 : 0)
  show.run(10 * FPS)
  expect(show.acts).not.toContain('kick')
  expect(show.things('goal_')).toEqual([])
})

test('catches up with a quick user', () => {
  const framesUntilGoal = (approvedAfter: number) => {
    const show = new Show()
    show.scene([1, 'image', true])
    show.run(approvedAfter)
    show.finish(1, 'goal')
    show.scene(null)
    const frames = show.until(() => show.things('goal_banner').length)
    expect(show.acts.slice(1, 6)).toEqual(['catch', 'crumple', 'roll', 'hold', 'kick'])
    return approvedAfter + frames
  }
  expect(framesUntilGoal(6)).toBeLessThan(0.75 * framesUntilGoal(60))
})

test('a file approved while the cat is busy with the one before goes in by itself', () => {
  const show = new Show()
  show.scene([1, 'image', true])
  show.until(() => show.act === 'hold')
  show.finish(1, 'goal')
  show.scene([2, 'sheet', true])
  show.run(6)
  show.finish(2, 'goal')
  show.scene(null)
  show.until(() => show.things('ball_sheet').length, 5 * FPS)
  show.run(15 * FPS)
  expect(show.acts.filter((act) => act === 'kick')).toHaveLength(1)
  expect(show.things('ball_')).toEqual([])
})

test('approving all sends the others in by themselves', () => {
  const show = new Show()
  show.scene([1, 'pdf', true], [[2, 'doc'], [3, 'sheet'], [4, 'image']])
  show.until(() => show.act === 'hold')
  show.run(5 * FPS)
  const homes = xs(show.logos).sort((a, b) => a - b)
  expect(homes).toHaveLength(3)
  expect(homes.slice(1).every((x, i) => x - homes[i]! > 15)).toBe(true) // not on top of each other
  for (const id of [1, 2, 3, 4]) show.finish(id, 'goal')
  show.scene(null)
  const seen = new Set<string>()
  for (let i = 0; i < 12 * FPS; i++) {
    show.tick()
    for (const [sprite] of show.things('ball_')) seen.add(sprite)
  }
  for (const kind of ['pdf', 'doc', 'sheet', 'image']) expect(seen).toContain(`ball_${kind}`)
  expect(show.acts.filter((act) => act === 'kick')).toHaveLength(1)
  expect(show.things('ball_')).toEqual([])
})

test('only a few of many waiting files are on stage', () => {
  const show = new Show()
  show.scene([1, 'pdf', true], Array.from({ length: 58 }, (_, i) => [i + 2, 'doc']))
  show.until(() => show.act === 'hold')
  expect(show.logos.length).toBeLessThanOrEqual(4)
  show.finish(40, 'goal') // one that was never on stage
})

test('worries when filing fails', () => {
  const show = new Show()
  show.scene([1, 'pdf', true])
  show.until(() => show.act === 'hold')
  show.stumble()
  show.until(() => show.act === 'worry', 5)
  show.until(() => show.act === 'hold')
  expect(show.things('ball_pdf')).toHaveLength(1)
})

test('a file can go back from ready to being read', () => {
  const show = new Show()
  show.scene([1, 'pdf', true])
  show.until(() => show.act === 'hold' && show.things('goal_front').length)
  show.scene([1, 'pdf', false])
  show.until(() => show.act === 'roll', 3)
  show.run(3 * FPS)
  expect(show.things('ball_pdf')).toHaveLength(1)
  expect(show.things('goal_')).toEqual([])
  show.scene([1, 'pdf', true])
  show.until(() => show.act === 'hold', 2 * FPS)
  expect(show.acts.filter((act) => act === 'catch')).toHaveLength(1) // it never let go of it
})

test('sleeps while paused', () => {
  const show = new Show().run(5)
  show.scene(null, [], true)
  show.until(() => show.act === 'lie')
  show.run(4 * FPS)
  expect(show.things('snooze').length).toBeGreaterThan(0)
  expect(show.logos).toEqual([])
  show.scene(null)
  show.run(20 * FPS)
  expect(show.logos).toHaveLength(3)
})

test('petting', () => {
  const show = new Show().run(2)
  expect(show.isCat(0, -20)).toBe(true)
  expect(show.isCat(60, -20)).toBe(false)
  show.pet()
  expect(show.things('heart')).toHaveLength(1)
})

test.each([[false, 'roll'], [true, 'hold']] as const)('settles at once without animations (ready: %s)', (ready, act) => {
  const show = new Show()
  show.scene([1, 'pdf', ready])
  show.settle()
  expect(show.act).toBe(act)
  expect(show.things('alert')).toEqual([])
  show.finish(1, 'goal')
  show.scene(null)
  show.settle()
  expect(['sit', 'lie']).toContain(show.act)
  expect(show.things('ball_')).toEqual([])
  expect(show.things('confetti')).toEqual([])
})

test('dozens at once are over soon', () => {
  const show = new Show()
  const files = Array.from({ length: 60 }, (_, id): [number, Kind] => [id, 'pdf'])
  show.scene([0, 'pdf', true], files.slice(1))
  show.until(() => show.act === 'hold')
  for (const [id] of files) show.finish(id, 'goal')
  show.scene(null)
  show.until(() => show.act === 'sit' && !show.things('goal_').length && !show.things('ball_').length, 25 * FPS)
})

describe('never gets stuck, whatever happens in whatever order', () => {
  test.each([0, 1, 2, 3, 4, 5, 6, 7])('seed %i', (seed) => {
    const show = new Show(seed)
    const random = dice(seed + 100)
    const choose = <T>(options: readonly T[]) => options[Math.floor(random() * options.length)]!
    const files = new Map<number, [kind: Kind, ready: boolean]>()
    let id = 0
    let asleep = false
    for (let i = 0; i < 250; i++) {
      const event = random()
      if (event < 0.35 && files.size < 9) files.set(++id, [choose(KINDS), false])
      else if (event < 0.6 && files.size) files.get(choose([...files.keys()]))![1] = random() < 0.9
      else if (event < 0.85 && files.size) {
        const done = choose([...files.keys()])
        files.delete(done)
        show.finish(done, choose(['goal', 'goal', 'away', 'gone']))
      } else if (event < 0.9) show.stumble()
      else if (event < 0.94) asleep = !asleep
      else if (event < 0.96) show.resize(choose([90, 95, 130]))
      const [first, ...rest] = [...files].sort(([, a], [, b]) => Number(b[1]) - Number(a[1]))
      show.scene(first ? [first[0], ...first[1]] : null, rest.map(([id, [kind]]) => [id, kind]), asleep)
      show.run(choose([0, 1, 3, 12, 40]))
    }
    for (const left of files.keys()) show.finish(left, 'goal')
    show.scene(null)
    show.run(60 * FPS)
    expect(show.things('ball_')).toEqual([])
    expect(show.things('goal_')).toEqual([])
    expect(show.logos).toHaveLength(3)
  })
})
