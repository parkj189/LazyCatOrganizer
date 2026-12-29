import { type Ref, useLayoutEffect, useRef, useState } from 'react'
import styles from './Line.module.css'

interface Props {
  text: string
  /** What to leave out if there isn't enough room */
  cut?: 'end' | 'middle' | 'start'
  /** Whether hovering shows the whole text then */
  hint?: boolean
  className?: string
  ref?: Ref<HTMLSpanElement>
}

/** Text on a single line. It takes the room that the whole text needs, or what it gets. */
export function Line({ text, cut = 'end', hint, className = '', ref }: Props) {
  return (
    <span
      ref={ref}
      className={`${styles.line} ${styles[cut]} ${className}`}
      data-hint={hint ? text : undefined}
      data-hint-if="cut"
    >
      {cut === 'middle' ? <Middle text={text} /> : cut === 'start' ? <bdi dir="ltr">{text}</bdi> : text}
    </span>
  )
}

/** Whether some of the text isn't shown */
export function isCut(element: Element) {
  return element.scrollWidth > element.clientWidth || element.scrollHeight > element.clientHeight + 2
}

/** CSS can't leave out the middle. The whole text stays there for its width and for screen readers. */
function Middle({ text }: { text: string }) {
  const whole = useRef<HTMLSpanElement>(null)
  const [shown, setShown] = useState(text)
  useLayoutEffect(() => {
    const line = whole.current!.parentElement!
    const fit = () => setShown(shorten(text, line, whole.current!))
    const observer = new ResizeObserver(fit)
    observer.observe(line)
    fit()
    return () => observer.disconnect()
  }, [text])
  return (
    <>
      <span ref={whole} className={shown === text ? undefined : styles.whole}>
        {text}
      </span>
      {shown !== text && (
        <span className={styles.shown} aria-hidden>
          {shown}
        </span>
      )}
    </>
  )
}

const pen = document.createElement('canvas').getContext('2d')!
const segmenter = new Intl.Segmenter()

/** As much of both ends as there is room for */
function shorten(text: string, line: Element, whole: Element) {
  const room = line.getBoundingClientRect().width
  if (whole.getBoundingClientRect().width <= room + 0.1) return text
  pen.font = getComputedStyle(line).font
  const letters = Array.from(segmenter.segment(text), ({ segment }) => segment)
  const keep = (count: number) =>
    `${letters.slice(0, count).join('')}…${letters.slice(letters.length - count).join('')}`
  let least = 0
  let most = letters.length >> 1
  while (least < most) {
    const count = (least + most + 1) >> 1
    if (pen.measureText(keep(count)).width <= room) least = count
    else most = count - 1
  }
  return keep(least)
}
