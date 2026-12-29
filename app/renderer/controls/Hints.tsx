import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { isCut } from './Line'
import styles from './Hints.module.css'

const DELAY = 500
const MARGIN = 6

/**
 * The tooltips of a window. An element has one if there's something in its `data-hint`.
 * With `data-hint-if="cut"` it only appears while the element's own text is cut off.
 */
export function Hints() {
  const [hint, setHint] = useState<{ text: string; target: Element } | null>(null)
  useEffect(() => {
    let target: HTMLElement | null = null
    let timer = 0
    const show = () => {
      const text = target?.dataset.hint
      setHint(target && text && (target.dataset.hintIf !== 'cut' || isCut(target)) ? { text, target } : null)
    }
    const changes = new MutationObserver(show) // "Pause watching" becomes "Resume watching"
    const over = (event: Event) => {
      const next =
        event.type === 'pointerover' ? (event.target as Element).closest<HTMLElement>('[data-hint]') : null
      if (next === target) return
      target = next
      clearTimeout(timer)
      changes.disconnect()
      setHint(null)
      if (!next) return
      changes.observe(next, { attributeFilter: ['data-hint'] })
      timer = window.setTimeout(show, DELAY)
    }
    document.addEventListener('pointerover', over)
    document.documentElement.addEventListener('pointerleave', over)
    return () => {
      clearTimeout(timer)
      changes.disconnect()
      document.removeEventListener('pointerover', over)
      document.documentElement.removeEventListener('pointerleave', over)
    }
  }, [])
  return hint && <Hint {...hint} />
}

/** A tooltip below its target, or above if there is no room */
export function Hint({ text, target }: { text: string; target: Element }) {
  const bubble = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const { style, offsetWidth: width, offsetHeight: height } = (bubble.current!.showPopover(), bubble.current!)
    const box = target.getBoundingClientRect()
    const below = box.bottom + MARGIN
    const left = box.left + (box.width - width) / 2
    style.left = `${Math.max(MARGIN, Math.min(left, innerWidth - width - MARGIN))}px`
    style.top = `${below + height + MARGIN <= innerHeight ? below : box.top - height - MARGIN}px`
  }, [text, target])
  return createPortal(
    <div ref={bubble} popover="manual" role="tooltip" className={styles.hint}>
      {text}
    </div>,
    document.body,
  )
}

/** Shows the whole text of a line that's cut off, without waiting for the pointer. */
export function Unasked({ text, target }: { text: string; target: Element }) {
  const [due, setDue] = useState('')
  useEffect(() => {
    const timer = setTimeout(setDue, DELAY, text)
    return () => clearTimeout(timer)
  }, [text])
  return due === text && isCut(target) && <Hint text={text} target={target} />
}
