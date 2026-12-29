import { Menu, nativeImage, Tray } from 'electron'
import type { Page, Status } from '../shared/protocol'
import icon from '../icons/app.ico?asset'
import { NAME } from './windows'

export interface TrayActions {
  open(): void
  /** A click on the icon itself, or on a notification from it */
  toggle(): void
  togglePause(): void
  openDashboard(page: Page): void
  quit(): void
}

export class TrayIcon {
  private readonly tray = new Tray(icon)
  private paused: boolean | undefined

  constructor(private readonly actions: TrayActions) {
    this.tray.on('click', actions.toggle)
    this.tray.on('balloon-click', actions.open)
    this.offer(false)
  }

  private offer(paused: boolean) {
    if (this.paused === paused) return
    this.paused = paused
    const { open, togglePause, openDashboard, quit } = this.actions
    this.tray.setContextMenu(
      Menu.buildFromTemplate([
        { label: 'Open', click: open },
        { label: paused ? 'Resume watching' : 'Pause watching', click: togglePause },
        { type: 'separator' },
        { label: 'Activity', click: () => openDashboard('activity') },
        { label: 'Find duplicate files', click: () => openDashboard('duplicates') },
        { label: 'Settings', click: () => openDashboard('settings') },
        { type: 'separator' },
        { label: 'Quit', click: quit },
      ]),
    )
  }

  update({ phase, waiting, text, paused }: Status) {
    this.offer(paused)
    const files = waiting + 1
    this.tray.setToolTip(
      `${NAME}\n${phase === 'review' ? `${files} ${files === 1 ? 'file' : 'files'} waiting for you` : text}`,
    )
  }

  notify(title: string, content: string) {
    this.tray.displayBalloon({ title, content, icon: nativeImage.createFromPath(icon), iconType: 'custom' })
  }

  remove() {
    this.tray.destroy()
  }
}
