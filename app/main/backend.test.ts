import { afterEach, expect, test, vi } from 'vitest'
import { SECTIONS } from '../shared/protocol'
import { Backend, type News } from './backend'

/** Speaks like the Python half, and says back what it's asked. */
const SCRIPT = `
  const say = (message) => console.log(JSON.stringify(message))
  for (const event of ['options', 'claude', 'status', 'history', 'folders']) say({ event, data: { event } })
  say({ event: 'duplicates', data: { state: 'idle', groups: [] } })
  say({ event: 'cat', data: ['scene', null, [], true] })
  say({ event: 'cat', data: ['stumble'] })
  require('node:readline').createInterface({ input: process.stdin }).on('line', (line) => {
    const { id, call, args } = JSON.parse(line)
    if (call === 'crash') { console.error('Out of fish'); process.exit(3) }
    if (call === 'scan') say({ event: 'duplicates', data: { state: 'scanning' } })
    say(call === 'fail' ? { id, error: 'No such folder' } : { id, result: [call, ...args] })
  })
`

function start() {
  const news: [keyof News, unknown][] = []
  const backend = new Backend(process.execPath, ['-e', SCRIPT], process.env, (event, data) => void news.push([event, data]))
  const call = (name: string, ...args: unknown[]) => backend.call(name as 'undo', ...(args as [number]))
  const heard = (wanted: keyof News) => news.filter(([event]) => event === wanted).map(([, data]) => data)
  return { backend, call, heard }
}

afterEach(() => void vi.restoreAllMocks())

test('it knows how things stand, and passes on questions', async () => {
  const { backend, call, heard } = start()
  await vi.waitFor(() => expect(backend.scene).toEqual(['scene', null, [], true]))
  expect(Object.keys(backend.state)).toEqual(SECTIONS)
  expect(backend.state.status).toEqual({ event: 'status' })
  expect(await Promise.all([call('undo', 7), call('skip', 'ü')])).toEqual([['undo', 7], ['skip', 'ü']])
  await expect(call('fail')).rejects.toThrow('No such folder')

  // About duplicates it only hears what's new.
  await call('scan')
  expect(backend.state.duplicates).toEqual({ state: 'scanning', groups: [] })

  await backend.end()
  await backend.end()
  expect(heard('stopped')).toEqual([])
})

test("if it can't run for long, it isn't started again", async () => {
  const { backend, call, heard } = start()
  await expect(Promise.all([call('crash'), call('undo')])).rejects.toThrow('The backend has ended')
  expect(heard('stopped')).toEqual([{ words: 'Out of fish\nIt ended with code 3.', again: false }])
  await backend.end()
})

test('it is started again if it ends all of a sudden', async () => {
  const { backend, call, heard } = start()
  await call('undo')
  const now = Date.now()
  vi.spyOn(Date, 'now').mockReturnValue(now + 40_000)
  await expect(call('crash')).rejects.toThrow()
  expect(heard('stopped')).toMatchObject([{ again: true }])
  expect(await call('undo', 1)).toEqual(['undo', 1])
  await vi.waitFor(() => expect(heard('options')).toHaveLength(2))
  await backend.end()
  expect(heard('stopped')).toHaveLength(1)
})

test('a program that is missing', async () => {
  const stopped = Promise.withResolvers<News['stopped']>()
  new Backend('no-such-program.exe', [], {}, (event, data) => {
    if (event === 'stopped') stopped.resolve(data as News['stopped'])
  })
  const { words, again } = await stopped.promise
  expect(words).toContain('ENOENT')
  expect(again).toBe(false)
})
