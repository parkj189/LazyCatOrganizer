import { appendFileSync, mkdirSync, renameSync, statSync } from 'node:fs'
import { join } from 'node:path'

/** Settings, history and logs. LAZYCAT_HOME points tests and trial runs somewhere else. */
export const HOME = process.env.LAZYCAT_HOME ?? join(process.env.LOCALAPPDATA!, 'LazyCatOrganizer')
export const LOGS = join(HOME, 'logs')

const FILE = join(LOGS, 'window.log')

/** What goes wrong on this side of the app. The Python half has a log of its own, app.log. */
export function log(text: string) {
  try {
    mkdirSync(LOGS, { recursive: true })
    if ((statSync(FILE, { throwIfNoEntry: false })?.size ?? 0) > 1_000_000) renameSync(FILE, `${FILE}.1`)
    appendFileSync(FILE, `${new Date().toISOString()} ${text}\n`)
  } catch {
    // Nothing to be done about it, and no reason to stop
  }
}
