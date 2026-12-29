import { BrowserWindow, type BrowserWindowConstructorOptions, nativeTheme, screen } from 'electron'
import { join } from 'node:path'
import icon from '../icons/app.ico?asset'
import { log } from './log'

export const NAME = 'LazyCatOrganizer'
const EDGE = 16 // distance from the corner of the screen
const SIZE = { width: 380, height: 570 }

function makeWindow(page: 'panel' | 'dashboard', options: BrowserWindowConstructorOptions) {
  const window = new BrowserWindow({
    title: NAME,
    icon,
    show: false,
    backgroundColor: nativeTheme.shouldUseDarkColors ? '#202020' : '#f3f3f3',
    webPreferences: { preload: join(import.meta.dirname, '../preload/index.cjs'), spellcheck: false },
    ...options,
  })
  const { webContents } = window
  // The windows show nothing but their own page.
  webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  webContents.on('will-navigate', (event) => event.preventDefault())
  webContents.on('console-message', ({ level, message, sourceId, lineNumber }) => {
    if (level === 'warning' || level === 'error') log(`${page}: ${message} (${sourceId}:${lineNumber})`)
  })
  let crashed = 0
  webContents.on('render-process-gone', (_, { reason }) => {
    log(`${page}: ${reason}`)
    if (Date.now() - crashed > 10_000) webContents.reload()
    crashed = Date.now()
  })
  const { ELECTRON_RENDERER_URL: server } = process.env // while developing
  if (server) void window.loadURL(`${server}/${page}.html`)
  else void window.loadFile(join(import.meta.dirname, `../renderer/${page}.html`))
  return window
}

/** The small window that stays on top. It's only ever hidden, so that it comes back at once. */
export class Panel {
  readonly window = makeWindow('panel', {
    ...SIZE, frame: false, resizable: false, maximizable: false, fullscreenable: false, alwaysOnTop: true,
  })
  private resting: NodeJS.Timeout | undefined
  private following: NodeJS.Timeout | undefined

  constructor(onMoved: (x: number, y: number) => void) {
    this.window.on('move', () => {
      clearTimeout(this.resting)
      this.resting = setTimeout(() => {
        const { x, y } = this.window.getBounds()
        if (this.isOpen) onMoved(x, y)
      }, 600)
    })
    for (const gone of ['hide', 'minimize'] as const) this.window.on(gone as 'hide', () => this.follow(false))
  }

  /** Whether it can be seen: not in the tray and not minimized */
  get isOpen() {
    return this.window.isVisible() && !this.window.isMinimized()
  }

  /** Goes where it was last time, or into the corner next to the tray. */
  place(spot: [x: number, y: number] | null) {
    const area = screen.getPrimaryDisplay().workArea
    let x = area.x + area.width - SIZE.width - EDGE
    let y = area.y + area.height - SIZE.height - EDGE
    if (spot && screen.getAllDisplays().some(({ bounds }) => contains(bounds, spot[0] + SIZE.width / 2, spot[1] + 40)))
      [x, y] = spot
    this.window.setBounds({ x, y, ...SIZE })
  }

  show(activate: boolean) {
    if (!activate) return this.window.showInactive()
    if (this.window.isMinimized()) this.window.restore()
    this.window.show()
  }

  /** Moves along with the mouse. There's no title bar that would do that. */
  follow(on: boolean) {
    clearInterval(this.following)
    if (!on) return
    const start = screen.getCursorScreenPoint()
    const { x, y } = this.window.getBounds()
    this.following = setInterval(() => {
      const mouse = screen.getCursorScreenPoint()
      // Always with the size. Between screens it would change a little otherwise.
      this.window.setBounds({ x: x + mouse.x - start.x, y: y + mouse.y - start.y, ...SIZE })
    }, 8)
  }
}

const contains = (area: Electron.Rectangle, x: number, y: number) =>
  x >= area.x && x < area.x + area.width && y >= area.y && y < area.y + area.height

export const makeDashboard = () =>
  makeWindow('dashboard', { width: 900, height: 640, minWidth: 680, minHeight: 460, useContentSize: true })
