/**
 * The Python half of the app, a process of its own that does everything with files.
 * It answers `call`s and says by itself what's new: a line of JSON for each message.
 * backend/lazycat/server.py is the other end.
 */

import { type ChildProcess, spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
import { type Args, type Calls, type Events, type Result, SECTIONS, type State, update } from '../shared/protocol'

export type News = State & Events & {
  /** It has ended, although nobody wanted that: the last it said, and whether it could be started again */
  stopped: { words: string; again: boolean }
}
type Listener = <Event extends keyof News>(event: Event, data: News[Event]) => void

const SHORT = 30_000 // milliseconds; if it ends sooner than this, starting it again won't help

export class Backend {
  /** How things stand, for windows that open later */
  state: Partial<State> = {}
  /** The cat's current scene, likewise */
  scene: Extract<Events['cat'], ['scene', ...unknown[]]> | null = null

  private process!: ChildProcess
  private started = 0
  private ending = false
  private words: string[] = [] // the last lines of what isn't meant for the windows
  private numbers = 0
  private waiting = new Map<number, { resolve: (result: never) => void; reject: (problem: Error) => void }>()

  constructor(
    private readonly command: string,
    private readonly args: string[],
    private readonly env: NodeJS.ProcessEnv,
    private readonly tell: Listener,
  ) {
    this.start()
  }

  private start() {
    this.started = Date.now()
    const child = spawn(this.command, this.args, { env: this.env, windowsHide: true })
    this.process = child
    createInterface(child.stdout).on('line', (line) => this.hear(JSON.parse(line)))
    createInterface(child.stderr).on('line', (line) => (this.words = [...this.words.slice(-20), line]))
    child.stdin.on('error', () => {}) // it has ended, which 'close' is about
    child.on('error', (problem) => this.words.push(problem.message))
    child.on('close', (code) => {
      for (const { reject } of this.waiting.values()) reject(new Error('The backend has ended'))
      this.waiting.clear()
      if (this.ending || code === 0) return
      const again = Date.now() - this.started > SHORT
      this.tell('stopped', { words: [...this.words, `It ended with code ${code}.`].join('\n'), again })
      if (again) this.start()
    })
  }

  private hear(message: { id: number; result?: never; error?: string } | { event: keyof (State & Events); data: never }) {
    if (!('event' in message)) {
      const { resolve, reject } = this.waiting.get(message.id)!
      this.waiting.delete(message.id)
      return message.error === undefined ? resolve(message.result!) : reject(new Error(message.error))
    }
    const { event, data } = message
    if (isSection(event)) this.state = update(this.state, event, data)
    else if (event === 'cat' && data[0] === 'scene') this.scene = data
    this.tell(event, data)
  }

  call<Name extends keyof Calls>(call: Name, ...args: Args<Calls, Name>): Promise<Result<Calls, Name>> {
    return new Promise((resolve, reject) => {
      const id = ++this.numbers
      this.waiting.set(id, { resolve, reject })
      this.process.stdin!.write(`${JSON.stringify({ id, call, args })}\n`)
    })
  }

  /** Lets it finish what it's doing with a file, and end. */
  async end() {
    this.ending = true
    if (this.process.exitCode !== null) return
    const ended = new Promise((resolve) => this.process.once('close', resolve))
    this.process.stdin!.end()
    await ended
  }
}

export function isSection(event: string): event is keyof State {
  return (SECTIONS as readonly string[]).includes(event)
}
