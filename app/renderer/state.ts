/** What a window knows: how things stand in the Python half of the app, as it last said. */

import { useSyncExternalStore } from 'react'
import { flushSync } from 'react-dom'
import { type Bridge, type CatMessage, type Page, SECTIONS, type State, update } from '../shared/protocol'

declare global {
  interface Window {
    lazycat: Bridge
  }
}

export const { call, desktop } = window.lazycat

let state = {} as State & { page: Page } // nobody asks before it's complete
const listeners = new Set<() => void>()

/** Listens to the rest of the app, and calls `render` as soon as everything is known. */
export function connect(render: () => void, onCat: (message: CatMessage) => void = () => {}) {
  let complete = false
  window.lazycat.listen((event, data) => {
    if (event === 'cat') return onCat(data as CatMessage)
    if (event === 'page') return showPage(data as Page)
    state = update(state, event, data as object)
    if (complete) return tell()
    complete = SECTIONS.every((section) => section in state)
    if (!complete) return
    flushSync(render)
    window.lazycat.rendered()
  })
}

export function showPage(page: Page) {
  state = { ...state, page }
  tell()
}

const tell = () => listeners.forEach((listener) => listener())

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => void listeners.delete(listener)
}

/** One section of the state, always up to date */
export function useApp<Section extends keyof typeof state>(section: Section) {
  return useSyncExternalStore(subscribe, () => state[section])
}
