import type { Phase } from '../shared/protocol'

/** What this needs from the rest of the app */
export interface Surroundings {
  panelIsOpen(): boolean
  phase(): Phase | undefined
  /** Whether the panel may open by itself */
  popup(): boolean | undefined
  /** False while a presentation or a game is on */
  mayInterrupt(): Promise<boolean>
  showPanel(): void
  notify(title: string, text: string): void
}

/**
 * What happens when a file needs an answer. The panel shows up, without taking the
 * keyboard away from whatever the user is doing, and not at all over a presentation.
 * Or there's a notification, for those who like that better.
 */
export class Attention {
  private news: string[] = [] // names of files to send a notification about
  private notifying: NodeJS.Timeout | undefined
  private later: NodeJS.Timeout | undefined

  constructor(private readonly here: Surroundings) {}

  async call(name = '') {
    if (!this.isNeeded()) return
    if (!this.here.popup()) {
      if (!name) return
      this.news.push(name)
      this.notifying ??= setTimeout(() => this.notify(), 1500)
    } else if (await this.here.mayInterrupt()) {
      if (this.isNeeded()) this.here.showPanel()
    } else {
      clearTimeout(this.later)
      this.later = setTimeout(() => this.call(), 5000)
    }
  }

  private isNeeded() {
    return !this.here.panelIsOpen() && this.here.phase() === 'review'
  }

  /** One notification for all the files that came within a moment */
  private notify() {
    const [first, ...others] = this.news
    this.news = []
    this.notifying = undefined
    if (!this.isNeeded()) return
    if (others.length) this.here.notify(`${others.length + 1} files need an answer`, `${first} and ${others.length} more`)
    else this.here.notify('Where should this go?', first!)
  }
}
