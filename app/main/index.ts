/** Starts the app: the Python half, the windows and the tray icon, and passes on what they tell each other. */

import { app, BrowserWindow, dialog, ipcMain, Menu, nativeTheme, shell, type WebContents } from 'electron'
import { access } from 'node:fs/promises'
import { dirname, join, normalize } from 'node:path'
import type { Args, DesktopCalls, Page, Result, State } from '../shared/protocol'
import { Attention } from './attention'
import { Backend, isSection, type News } from './backend'
import { HOME, log, LOGS } from './log'
import { TrayIcon } from './tray'
import { makeDashboard, NAME, Panel } from './windows'

app.setPath('userData', join(HOME, 'window')) // what Chromium keeps for itself
app.setAppUserModelId(NAME) // lets Windows group the windows and notifications
app.disableHardwareAcceleration() // for a small cat that would only take more memory and wake the graphics card
app.commandLine.appendSwitch('no-proxy-server') // or a process stands by for going online, which no window ever does
Menu.setApplicationMenu(null)
for (const surprise of ['uncaughtException', 'unhandledRejection'])
  process.on(surprise, (problem) => log(problem?.stack ?? String(problem)))

// If the app is running already, that one shows itself now.
if (app.requestSingleInstanceLock()) void app.whenReady().then(run)
else app.exit()

function run() {
  const listening = new Set<WebContents>() // windows whose page has loaded
  const ready = { panel: Promise.withResolvers<void>(), dashboard: Promise.withResolvers<void>() } // to be seen
  let started = false
  let quitting = false
  let dashboard: BrowserWindow | undefined
  let page: Page = 'activity' // the one to show in the dashboard

  // -- the Python half ------------------------------------------------------

  const reactions: { [Event in keyof News]?: (data: News[Event]) => void } = {
    hello({ panel: spot, damaged }) {
      if (!started) panel.place(spot)
      // It had to be started again. What the windows know isn't so any more.
      else for (const window of BrowserWindow.getAllWindows()) window.webContents.reload()
      started = true
      if (damaged)
        tray.notify(NAME, "The file with the history was damaged, so I had to start a new one. Your files aren't affected.")
    },
    options: ({ theme }) => (nativeTheme.themeSource = theme),
    status: (status) => tray.update(status),
    needsAnswer: (name) => attention.call(name),
    summoned: () => showPanel(),
    taken: () => giveUp(`An older ${NAME} is still running. Quit it from its icon in the tray, then start this app again.`),
    broken: (problem) => giveUp(`${NAME} can't start: ${problem}\n\nThe details are in ${LOGS}.`),
    stopped({ words, again }) {
      log(`The Python half has stopped.\n${words}`)
      if (!again) giveUp(`${NAME} can't go on, because a part of it has stopped.\n\nThe details are in ${LOGS}.`)
    },
  }
  const backend = new Backend(...backendCommand(), (event, data) => {
    if (isSection(event)) listening.forEach((window) => window.send('news', event, data))
    else if (event === 'cat' && listening.has(panel.window.webContents)) tell(panel.window, event, data)
    ;(reactions[event] as ((data: unknown) => void) | undefined)?.(data)
  })

  // -- the windows ----------------------------------------------------------

  const panel = new Panel((x, y) => backend.call('rememberPanel', x, y))
  const tray = new TrayIcon({
    open: () => showPanel(),
    toggle: () => (panel.isOpen ? hidePanel() : showPanel()),
    togglePause: () => backend.call('togglePause'),
    openDashboard,
    quit: () => app.quit(),
  })
  const attention = new Attention({
    panelIsOpen: () => panel.isOpen,
    phase: () => backend.state.status?.phase,
    popup: () => backend.state.options?.popup,
    mayInterrupt: () => backend.call('mayInterrupt'),
    showPanel: () => showPanel(false),
    notify: (title, text) => tray.notify(title, text),
  })

  async function showPanel(activate = true) {
    await ready.panel.promise
    panel.show(activate)
  }

  async function hidePanel() {
    panel.window.hide()
    if (await backend.call('explainTray'))
      tray.notify(NAME, "I'm still watching from down here. Click my icon to bring me back.")
  }

  async function openDashboard(wanted: Page) {
    page = wanted
    if (!dashboard) {
      dashboard = makeDashboard()
      onlyHide(dashboard, () => dashboard!.hide())
    }
    if (listening.has(dashboard.webContents)) tell(dashboard, 'page', page)
    await ready.dashboard.promise
    if (dashboard.isMinimized()) dashboard.restore()
    dashboard.show()
  }

  /** Closing a window only puts it away, unless the whole app is about to end. */
  function onlyHide(window: BrowserWindow, hide: () => void) {
    window.on('close', (event) => {
      if (quitting) return
      event.preventDefault()
      hide()
    })
  }
  onlyHide(panel.window, hidePanel)

  // -- what the windows ask for ---------------------------------------------

  let picking = false // a double click must not open two dialogs
  const desktop: Answers<DesktopCalls> = {
    openDashboard,
    hidePanel,
    minimize: () => panel.window.minimize(),
    drag: (step) => panel.follow(step === 'start'),
    async pickFolder(title, defaultPath) {
      if (picking) return ''
      picking = true
      try {
        const asking = BrowserWindow.getFocusedWindow() ?? panel.window
        const { filePaths } = await dialog.showOpenDialog(asking, { title, defaultPath, properties: ['openDirectory'] })
        return filePaths[0] ?? ''
      } finally {
        picking = false
      }
    },
    async reveal(path) {
      if (await exists(path)) shell.showItemInFolder(normalize(path))
      else if (await exists(dirname(path))) await shell.openPath(dirname(path))
    },
    async openLogs() {
      await shell.openPath(LOGS)
    },
  }
  ipcMain.handle('desktop', (_, name, args) => desktop[name as 'reveal'](...(args as [string])))
  ipcMain.handle('call', (_, name, args) => backend.call(name, ...args))
  ipcMain.on('listening', ({ sender }) => {
    listening.add(sender)
    sender.once('destroyed', () => listening.delete(sender))
    sender.once('did-start-loading', () => listening.delete(sender))
    if (sender === dashboard?.webContents) tell(dashboard, 'page', page)
    else if (backend.scene) tell(panel.window, 'cat', backend.scene)
    // The last of these is what makes it render.
    for (const [section, data] of Object.entries(backend.state)) sender.send('news', section, data)
  })
  ipcMain.on('rendered', ({ sender }) =>
    ready[sender === panel.window.webContents ? 'panel' : 'dashboard'].resolve(),
  )

  // -- the beginning and the end --------------------------------------------

  void ready.panel.promise.then(() => {
    if (!process.argv.includes('--quiet') || backend.state.status?.phase === 'setup') void showPanel()
    else panel.window.hide() // Until that has happened once, its page believes it can be seen, and the cat keeps moving.
  })

  function giveUp(message: string) {
    dialog.showMessageBoxSync({ type: 'info', title: NAME, message })
    app.quit()
  }

  app.on('second-instance', () => {
    if (quitting) app.relaunch({ args: process.argv.slice(1).filter((arg) => arg !== '--quiet') })
    else void showPanel()
  })
  app.on('before-quit', () => (quitting = true))
  app.on('will-quit', (event) => {
    event.preventDefault()
    tray.remove()
    void backend.end().then(() => app.exit())
  })
}

type Answers<All> = { [Name in keyof All]: (...args: Args<All, Name>) => Result<All, Name> | Promise<Result<All, Name>> }

function tell<Event extends 'page' | keyof News | keyof State>(window: BrowserWindow, event: Event, data: unknown) {
  window.webContents.send('news', event, data)
}

const exists = (path: string) => access(path).then(() => true, () => false)

/** How to start the Python half */
function backendCommand(): [command: string, args: string[], env: NodeJS.ProcessEnv] {
  // With this, Windows can start the whole app when somebody signs in.
  const launcher = app.isPackaged ? [process.execPath] : [process.execPath, app.getAppPath()]
  const env = { ...process.env, LAZYCAT_LAUNCHER: launcher.map((part) => `"${part}"`).join(' ') }
  if (app.isPackaged) return [join(process.resourcesPath, 'backend', 'LazyCatBackend.exe'), [], env]
  const folder = join(app.getAppPath(), 'backend')
  const script = process.env.LAZYCAT_BACKEND ?? join(folder, 'main.py') // the tests have one of their own
  return [join(folder, '.venv', 'Scripts', 'python.exe'), [script], env]
}
