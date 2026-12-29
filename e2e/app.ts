/**
 * The whole app, as it is: Electron, the windows, and the Python half behind them.
 * Only what's outside of it is replaced by stand-ins, see unseen.cjs and backend.py.
 */

import { _electron, type ElectronApplication, type Page, test as base } from '@playwright/test'
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import type { Calls, Page as DashboardPage } from '../app/shared/protocol'

const ROOT = join(import.meta.dirname, '..')
const { expect } = base

/** What backend.py adds to the calls */
interface Pretending {
  pretend(changes: Partial<{
    /** A kind of problem that every request to Claude has, unless the key is "good-key" */
    fail: string | null
    delay: number
    /** What Claude says about a file, by name, or "*" for all; the folder is the end of its path. */
    answers: Record<string, object>
    keys_accepted: boolean
    may_interrupt: boolean
  }>): void
  /** Puts a message into the status line. */
  say(text: string): void
}
type AllCalls = Calls & Pretending

export class App {
  readonly downloads: string
  readonly documents: string
  /** What went wrong in a window without anybody noticing */
  readonly complaints: string[] = []

  private constructor(readonly electron: ElectronApplication, readonly panel: Page, readonly world: string) {
    this.downloads = join(world, 'Downloads')
    this.documents = join(world, 'Documents')
    this.listenTo(panel)
  }

  static async launch(world = App.world(), ...args: string[]) {
    const electron = await _electron.launch(App.command(world, ...args))
    return new App(electron, await electron.firstWindow(), world)
  }

  /** A folder with everything the app gets to see of a computer */
  static world() {
    const world = mkdtempSync(join(tmpdir(), 'lazycat-'))
    for (const folder of ['Downloads', 'Documents']) mkdirSync(join(world, folder))
    return world
  }

  /** How to start Electron with it */
  static command(world: string, ...args: string[]) {
    const { ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_BASE_URL, ...env } = process.env
    return {
      colorScheme: null, // the app's own setting counts
      args: ['-r', join(import.meta.dirname, 'unseen.cjs'), ROOT, ...args],
      env: { ...env, LAZYCAT_HOME: join(world, 'home'), LAZYCAT_BACKEND: join(import.meta.dirname, 'backend.py') } as {
        [name: string]: string
      },
    }
  }

  private listenTo(window: Page) {
    window.on('console', (message) => {
      if (['error', 'warning'].includes(message.type())) this.complaints.push(message.text())
    })
    window.on('pageerror', (problem) => this.complaints.push(problem.message))
    // The windows have no business outside of the app's own files.
    window.on('request', (request) => {
      if (!request.url().startsWith('file:')) this.complaints.push(request.url())
    })
  }

  // -- what the user does ---------------------------------------------------

  /** Asks the Python half, the way the windows do. */
  call<Name extends keyof AllCalls>(name: Name, ...args: Parameters<AllCalls[Name]>) {
    return this.panel.evaluate(
      ([name, args]) => window.lazycat.call(name as keyof Calls, ...(args as never)),
      [name, args] as [string, unknown[]],
    ) as Promise<ReturnType<AllCalls[Name]>>
  }

  click(button: string, window = this.panel) {
    return window.getByRole('button', { name: button, exact: true }).click()
  }

  /** Sets things up the way a user does, by picking a folder to sort into. It has these folders inside. */
  async setUp(...folders: string[]) {
    for (const folder of folders) mkdirSync(join(this.documents, folder), { recursive: true })
    await this.pick(this.documents)
    await this.click('Choose a folder')
    await this.hasSeen(['dialog', 'Where do you keep your files?'])
    await expect.poll(async () => (await this.call('matchFolders', '')).length).toBeGreaterThan(folders.length)
  }

  /** The folder that the user picks in the next dialog */
  pick(folder: string) {
    return this.electron.evaluate((_, folder) => void (stage.picked = folder), folder)
  }

  clickTray() {
    return this.electron.evaluate(() => void stage.tray.emit('click'))
  }

  /** Waits until this is what the user has seen outside of the windows since the last time. */
  async hasSeen(...events: string[][]) {
    await expect.poll(() => this.electron.evaluate(() => stage.seen)).toEqual(events)
    await this.electron.evaluate(() => void stage.seen.splice(0))
  }

  async openDashboard(page: DashboardPage = 'activity') {
    const opening = this.electron.windows().length < 2 ? this.electron.waitForEvent('window') : undefined
    await this.panel.evaluate((page) => window.lazycat.desktop('openDashboard', page), page)
    if (!opening) return this.electron.windows()[1]!
    const dashboard = await opening
    this.listenTo(dashboard)
    return dashboard
  }

  // -- the files, and what becomes of them ----------------------------------

  write(path: string, content = `content of ${path}`) {
    mkdirSync(dirname(path), { recursive: true })
    writeFileSync(path, content)
    return path
  }

  download(name: string, content?: string) {
    return this.write(join(this.downloads, name), content)
  }

  /** The part of the panel below the cat */
  get card() {
    return this.panel.getByRole('main')
  }

  /** Waits until it's this file that needs an answer. */
  async asksAbout(name: string) {
    await expect(this.card).toContainText(name)
    await expect(this.card.getByRole('button', { name: 'Approve', exact: true })).toBeVisible()
  }

  /** Waits until there is nothing left to decide. */
  async isIdle() {
    await expect(this.card.getByRole('button', { name: 'Find duplicates' })).toBeVisible()
  }

  /** Waits until there is a file at this place in Documents. */
  async hasFiled(path: string) {
    await expect.poll(() => existsSync(join(this.documents, path))).toBe(true)
  }

  async close() {
    await this.electron.close()
    expect(this.complaints).toEqual([])
  }
}

declare global {
  /** In Electron, see unseen.cjs */
  var stage: {
    seen: [what: string, ...details: string[]][]
    picked: string
    mouse: Electron.Point
    tray: Electron.Tray
    menu: Electron.Menu
    hint: string
  }
}

export const test = base.extend<{ world: string; app: App }>({
  async world({}, use) {
    const world = App.world()
    await use(world)
    rmSync(world, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 })
  },
  /** Just started for the very first time */
  async app({ world }, use) {
    const app = await App.launch(world)
    await app.hasSeen(['show'])
    await use(app)
    await app.close()
  },
})
export { expect }
