/**
 * Loaded into Electron before the app. It keeps the tests out of the way of whoever is
 * using the computer: the windows are transparent all the time and only act as if they
 * were shown and hidden, and Explorer, folder dialogs and notifications stay away.
 * `stage` has a record of all that.
 */

const { app, BrowserWindow, dialog, screen, shell, Tray } = require('electron')

const stage = (globalThis.stage = {
  /** What the user would have seen: [what, ...details] */
  seen: [],
  /** The folder that the user picks next */
  picked: '',
  /** Where the mouse is on the screen */
  mouse: { x: 0, y: 0 },
  tray: undefined,
  menu: undefined,
})
app.once('ready', () => (screen.getCursorScreenPoint = () => stage.mouse))

// If they were hidden, they would only get one frame per second.
const { showInactive } = BrowserWindow.prototype
app.on('browser-window-created', (_, window) => {
  window.setOpacity(0)
  window.setIgnoreMouseEvents(true)
  window.setSkipTaskbar(true)
  showInactive.call(window)
})

const states = new WeakMap()
const changes = { show: 'shown', showInactive: 'shown', restore: 'shown', minimize: 'minimized', hide: 'hidden' }
for (const [name, state] of Object.entries(changes))
  BrowserWindow.prototype[name] = function () {
    states.set(this, state)
    stage.seen.push([name])
    this.emit(name)
  }
BrowserWindow.prototype.isVisible = function () {
  return states.has(this) && states.get(this) !== 'hidden'
}
BrowserWindow.prototype.isMinimized = function () {
  return states.get(this) === 'minimized'
}

dialog.showOpenDialog = async (_, { title }) => {
  stage.seen.push(['dialog', title])
  return { filePaths: stage.picked ? [stage.picked] : [] }
}
dialog.showMessageBoxSync = (_, { message } = _) => stage.seen.push(['message', message])
shell.showItemInFolder = (path) => stage.seen.push(['reveal', path])
shell.openPath = async (path) => stage.seen.push(['open', path]) && ''

const { setToolTip, setContextMenu } = Tray.prototype
Tray.prototype.setToolTip = function (text) {
  stage.hint = text
  setToolTip.call(this, text)
}
Tray.prototype.setContextMenu = function (menu) {
  stage.tray = this
  stage.menu = menu
  setContextMenu.call(this, menu)
}
Tray.prototype.displayBalloon = ({ title, content }) => stage.seen.push(['balloon', title, content])
