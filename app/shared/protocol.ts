/**
 * What the windows and the Python half of the app (backend/lazycat) tell each other.
 *
 * Python sends a section of the `State` whenever something in it has changed, and a few
 * `Events`. The windows send `Calls`, each of which is answered. controller.py has the
 * other side of all three.
 */

export type Kind =
  | 'pdf' | 'doc' | 'sheet' | 'slides' | 'image' | 'archive' | 'text' | 'code' | 'audio' | 'video' | 'app' | 'other'

export type Phase = 'setup' | 'idle' | 'thinking' | 'review'
export type Action = 'move' | 'new' | 'delete'
export type Page = 'activity' | 'duplicates' | 'settings'
export type Theme = 'system' | 'light' | 'dark'

export interface Folder {
  path: string
  /** As shown to the user: "Documents › Finance" */
  label: string
  /** Whether the app made it, which is when it may rename it */
  own: boolean
}

export interface Suggestion {
  /** No two suggestions have the same, not even for the same file. */
  number: number
  /** The user has answered, and it's being carried out. */
  busy: boolean
  /** Why carrying out the last answer failed */
  error: string
  action: Action
  folder: Folder
  subfolder: string
  filename: string
  renameTo: string
  reason: string
  source: 'claude' | 'learned' | 'duplicate' | 'offline'
  sure: boolean
  /** The identical file that is there already, if there is one */
  original: string
  originalLabel: string
}

/** The file the panel is about: the one under review, or the one being read. */
export interface Card {
  id: number
  name: string
  kind: Kind
  about: string
  suggestion: Suggestion | null
}

export interface Status {
  phase: Phase
  text: string
  /** Whether `text` is a message that will be gone soon */
  flashing: boolean
  /** The history entries that Undo next to the message takes back */
  undoable: number[]
  paused: boolean
  reachable: boolean
  missing: string[]
  /** Whether all library folders are missing */
  stranded: boolean
  /** Files in line behind the one on the card */
  waiting: number
  sureCount: number
  card: Card | null
}

export interface Entry {
  id: number
  action: 'moved' | 'deleted' | 'skipped' | 'failed'
  name: string
  oldName: string
  kind: Kind
  where: string
  when: string
  reason: string
  undone: boolean
  undoable: boolean
  /** Why it couldn't be undone */
  problem: string
  path: string
}

export interface CopyOfFile {
  path: string
  name: string
  where: string
  /** Whether it's one of the clearest cases for the Recycle Bin */
  surplus: boolean
}

export interface CopyGroup {
  size: number
  sizeText: string
  kind: Kind
  name: string
  files: CopyOfFile[]
}

export interface Duplicates {
  state: 'idle' | 'scanning' | 'done' | 'removing'
  done: number
  total: number
  groups: CopyGroup[]
  files: number
  onlineOnly: number
  note: string
  /** Which scan this is the result of */
  number: number
}

export interface Model {
  id: string
  name: string
  about: string
}

export interface Options {
  watchFolder: string
  watchLabel: string
  libraryFolders: string[]
  model: string
  models: Model[]
  theme: Theme
  popup: boolean
  hasKey: boolean
  signIn: boolean
  autostart: boolean
  version: string
}

export interface ClaudeStatus {
  state: '' | 'checking' | 'ok' | 'nokey' | 'key' | 'model' | 'credit' | 'busy' | 'network' | 'answer'
  needsSettings: boolean
  text: string
}

export interface State {
  options: Options
  claude: ClaudeStatus
  status: Status
  /** The whole list is only sent when asked for (`Calls.history`), which is due when `revision` changes. */
  history: { recent: Entry[]; revision: number }
  /** Changes whenever `Calls.matchFolders` has something new to say */
  folders: { revision: number }
  duplicates: Duplicates
}

export const SECTIONS = ['options', 'claude', 'status', 'history', 'folders', 'duplicates'] as const satisfies
  readonly (keyof State)[]

export interface Star {
  id: number
  kind: Kind
  ready: boolean
}
export type Waiting = Pick<Star, 'id' | 'kind'>
/** How a file can leave: filed, skipped, or simply not there any more */
export type Ending = 'goal' | 'away' | 'gone'
export type CatMessage =
  | ['scene', star: Star | null, waiting: Waiting[], asleep: boolean]
  | ['finish', id: number, how: Ending]
  | ['stumble']

export interface Hello {
  version: string
  /** Where settings, history and logs are */
  home: string
  /** The history was damaged, so there's a new one */
  damaged: boolean
  /** Where the panel was last time */
  panel: [x: number, y: number] | null
}

export interface Events {
  hello: Hello
  cat: CatMessage
  /** A file has just become ready for review */
  needsAnswer: string
  /** Somebody has started one of the older versions, which leave the stage to this one */
  summoned: null
  /** One of the older versions is running, and there can only be one */
  taken: null
  broken: string
}

/** What the user has chosen on the card */
export interface Choice {
  action: Action
  folder: string
  subfolder: string
  filename: string
  renameTo: string
}
/** What's wrong with it, by field */
export type Problems = Partial<Record<'folder' | 'subfolder' | 'filename' | 'renameTo', string>>

export interface Match extends Folder {
  short: string
  parent: string
  /** Whether it's one of the library folders themselves */
  root: boolean
}

export interface Plan {
  files: { id: number; kind: Kind; name: string; where: string }[]
  remaining: number
}

export type Settable = Pick<Options, 'model' | 'signIn' | 'theme' | 'popup' | 'autostart'>

export interface Calls {
  check(choice: Choice): Problems
  approve(id: number, choice: Choice): Problems
  skip(id: number): void
  askAgain(id: number): void
  plan(): Plan
  approveAll(ids: number[]): void
  undoLast(entries: number[]): void
  undo(entry: number): void
  refreshFolders(): void
  matchFolders(query: string): Match[]
  history(): Entry[]
  scan(): void
  cancelScan(): void
  removeCopies(paths: string[]): void
  setOption<Name extends keyof Settable>(name: Name, value: Settable[Name]): void
  setWatchFolder(path: string): void
  addLibraryFolder(path: string): void
  removeLibraryFolder(path: string): void
  /** Both return what went wrong. */
  saveKey(key: string): string
  removeKey(): string
  checkClaude(): void
  togglePause(): void
  rememberPanel(x: number, y: number): void
  /** Whether the user has yet to be told that the app goes on in the tray */
  explainTray(): boolean
  /** False while a presentation or a game is on */
  mayInterrupt(): boolean
}

/** What only Electron can do for the windows */
export interface DesktopCalls {
  openDashboard(page: Page): void
  /** Lets the user pick a folder; '' if they don't. */
  pickFolder(title: string, start: string): string
  /** Shows a file in Explorer. */
  reveal(path: string): void
  openLogs(): void
  minimize(): void
  hidePanel(): void
  /** From 'start' to 'end' the panel follows the mouse. */
  drag(step: 'start' | 'end'): void
}

export type Args<All, Name extends keyof All> = All[Name] extends (...args: infer A) => unknown ? A : never
export type Result<All, Name extends keyof All> = All[Name] extends (...args: never[]) => infer R ? R : never
type Asking<All> = <Name extends keyof All>(name: Name, ...args: Args<All, Name>) => Promise<Result<All, Name>>

/** Everything a window can hear about. `page` is the one to show in the big window. */
export type Heard = State & { cat: CatMessage; page: Page }

/** What the preload script puts into the windows as `window.lazycat` */
export interface Bridge {
  /** Asks the Python half. */
  call: Asking<Calls>
  /** Asks Electron. */
  desktop: Asking<DesktopCalls>
  /** From now on `heard` is called for everything there is to know, beginning with how things stand. */
  listen(heard: <Event extends keyof Heard>(event: Event, data: Heard[Event]) => void): void
  /** Now there is something to see, so the window can be shown. */
  rendered(): void
}

/** The state after news about one section. About duplicates, only what has changed is sent. */
export function update<Known extends Partial<State>>(state: Known, section: keyof State, news: object): Known {
  return { ...state, [section]: section === 'duplicates' ? { ...state.duplicates, ...news } : news }
}
