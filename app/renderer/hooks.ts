import { useEffect, useEffectEvent, useState, useSyncExternalStore } from 'react'

/** Whether a media query holds right now */
export function useMedia(query: string) {
  return useSyncExternalStore(
    (changed) => {
      const media = matchMedia(query)
      media.addEventListener('change', changed)
      return () => media.removeEventListener('change', changed)
    },
    () => matchMedia(query).matches,
  )
}

export const useDark = () => useMedia('(prefers-color-scheme: dark)')
/** Animation effects are switched off in Windows. */
export const useStill = () => useMedia('(prefers-reduced-motion: reduce)')

function onResize(changed: () => void) {
  addEventListener('resize', changed)
  return () => removeEventListener('resize', changed)
}

/** How wide the window is, and how many screen pixels there are to a CSS pixel. Both can change on another screen. */
export const useWidth = () => useSyncExternalStore(onResize, () => innerWidth)
export const useRatio = () => useSyncExternalStore(onResize, () => devicePixelRatio)

/** Whether the window can be seen: neither hidden nor minimized */
export function useVisible() {
  return useSyncExternalStore(
    (changed) => {
      document.addEventListener('visibilitychange', changed)
      return () => document.removeEventListener('visibilitychange', changed)
    },
    () => document.visibilityState === 'visible',
  )
}

/**
 * After a click something else can move under the pointer, and a second click must
 * not hit that. `pause()` when it's clicked, and don't react while `paused`.
 */
export function usePause(): [paused: boolean, pause: () => void] {
  const [until, setUntil] = useState(0)
  useEffect(() => {
    const timer = setTimeout(setUntil, until - Date.now(), 0)
    return () => clearTimeout(timer)
  }, [until])
  return [until > 0, () => setUntil(Date.now() + 600)]
}

const onEscape: (() => void)[] = []
addEventListener('keydown', (event) => {
  // An open list closes by itself.
  if (event.key !== 'Escape' || event.isComposing || document.querySelector('[popover=auto]:popover-open')) return
  onEscape.at(-1)?.()
})

/** What the Esc key does. It's for whatever has come up last. */
export function useEscape(action: () => void) {
  const latest = useEffectEvent(action)
  useEffect(() => {
    const act = () => latest()
    onEscape.push(act)
    return () => void onEscape.splice(onEscape.indexOf(act), 1)
  }, [])
}
