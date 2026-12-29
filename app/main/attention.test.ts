import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { Attention } from './attention'

beforeEach(() => void vi.useFakeTimers())
afterEach(() => void vi.useRealTimers())

function setUp() {
  const now = { open: false, reviewing: true, popup: true, free: true }
  const seen: string[] = []
  const attention = new Attention({
    panelIsOpen: () => now.open,
    phase: () => (now.reviewing ? 'review' : 'idle'),
    popup: () => now.popup,
    mayInterrupt: async () => now.free,
    showPanel() {
      now.open = true
      seen.push('panel')
    },
    notify: (title, text) => seen.push(`${title}: ${text}`),
  })
  return { now, seen, attention }
}

test('the panel comes up when there is something to answer', async () => {
  const { seen, attention } = setUp()
  await attention.call('a.txt')
  await attention.call('b.txt') // it's open already
  expect(seen).toEqual(['panel'])
})

test('nothing comes up when there is nothing to answer', async () => {
  const { now, seen, attention } = setUp()
  now.reviewing = false
  await attention.call('a.txt')
  now.popup = false
  await attention.call('a.txt')
  await vi.runAllTimersAsync()
  expect(seen).toEqual([])
})

test('a presentation is over before the panel comes up', async () => {
  const { now, seen, attention } = setUp()
  now.free = false
  await attention.call('a.txt')
  await attention.call('b.txt')
  await vi.advanceTimersByTimeAsync(60_000)
  expect(seen).toEqual([])
  now.free = true
  await vi.advanceTimersByTimeAsync(5_000)
  expect(seen).toEqual(['panel'])
  expect(vi.getTimerCount()).toBe(0)
})

test('what has been answered in the meantime needs no attention', async () => {
  const { now, seen, attention } = setUp()
  now.free = false
  await attention.call('a.txt')
  now.free = true
  now.reviewing = false
  await vi.advanceTimersByTimeAsync(10_000)
  expect(seen).toEqual([])
})

test('one notification for all that come together', async () => {
  const { now, seen, attention } = setUp()
  now.popup = false
  await attention.call('a.txt')
  await vi.advanceTimersByTimeAsync(1_000)
  await attention.call('b.txt')
  await attention.call('c.txt')
  await vi.advanceTimersByTimeAsync(500)
  expect(seen).toEqual(['3 files need an answer: a.txt and 2 more'])
  await attention.call('d.txt')
  await vi.runAllTimersAsync()
  expect(seen.slice(1)).toEqual(['Where should this go?: d.txt'])
})

test('no notification for somebody who is looking at the panel by then', async () => {
  const { now, seen, attention } = setUp()
  now.popup = false
  await attention.call('a.txt')
  now.open = true
  await vi.runAllTimersAsync()
  expect(seen).toEqual([])
})
