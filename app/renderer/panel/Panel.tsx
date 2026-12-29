import { type PointerEvent, useRef, useState } from 'react'
import { fit, type Pictures } from '../cat/sprites'
import { Stage, type StageHandle } from '../cat/Stage'
import { GlyphButton, PlainButton } from '../controls/Buttons'
import { Hints, Unasked } from '../controls/Hints'
import { Line } from '../controls/Line'
import { useEscape, useRatio, useWidth } from '../hooks'
import { call, desktop, useApp } from '../state'
import { HomeCard } from './HomeCard'
import styles from './Panel.module.css'
import { ReviewCard } from './ReviewCard'
import { SetupCard } from './SetupCard'

const ROOM = 144 // height of the cat's room

/**
 * The small window that stays on top: the cat's room above, one card below.
 * It never changes size; only what's on the card does.
 */
export function Panel({ pictures }: { pictures: Pictures }) {
  const { phase, card } = useApp('status')
  useEscape(() => desktop('hidePanel'))
  return (
    <>
      <Room pictures={pictures} />
      <main className={styles.card}>
        {phase === 'setup' ? (
          <SetupCard />
        ) : phase === 'review' && card?.suggestion ? (
          <ReviewCard card={card} suggestion={card.suggestion} />
        ) : (
          <HomeCard thinkingAbout={phase === 'thinking' ? card : null} />
        )}
      </main>
      <Hints />
    </>
  )
}

function Room({ pictures }: { pictures: Pictures }) {
  const { text, phase, flashing, undoable, paused } = useApp('status')
  const size = fit(useWidth(), ROOM, useRatio())
  const stage = useRef<StageHandle>(null)
  const [line, setLine] = useState<HTMLSpanElement | null>(null)
  const pull = usePull((x, y) => stage.current!.touch(x, y))
  return (
    <header className={styles.room} style={{ height: ROOM }} {...pull}>
      <Stage size={size} pictures={pictures} handle={stage} />
      {/* On the front edge of the stage */}
      <div className={styles.front} style={{ height: size.apron }}>
        <Line
          ref={setLine}
          text={text}
          cut={phase === 'thinking' ? 'middle' : 'end'} // file names end in what matters
          hint={!flashing}
          className={styles.status}
        />
        {flashing && line && <Unasked text={text} target={line} />}
        <div className={styles.controls} onPointerDown={(event) => event.stopPropagation()}>
          {undoable.length > 0 && (
            <PlainButton text="Undo" className={styles.undo} onClick={() => call('undoLast', undoable)}>
              Undo
            </PlainButton>
          )}
          <GlyphButton
            glyph={paused ? '\uE768' : '\uE769'}
            text={paused ? 'Resume watching' : 'Pause watching'}
            onClick={() => call('togglePause')}
          />
          <GlyphButton glyph={'\uE713'} text="Settings" onClick={() => desktop('openDashboard', 'settings')} />
          <GlyphButton glyph={'\uE921'} text="Minimize" onClick={() => desktop('minimize')} />
        </div>
      </div>
    </header>
  )
}

/** The room is also what the window is moved by. A click that doesn't move it is a `tap`. */
function usePull(tap: (x: number, y: number) => void) {
  const start = useRef<{ x: number; y: number; pulling: boolean } | null>(null)
  const end = () => {
    if (start.current?.pulling) void desktop('drag', 'end')
    start.current = null
  }
  return {
    onPointerDown(event: PointerEvent) {
      if (event.button !== 0) return
      event.currentTarget.setPointerCapture(event.pointerId)
      start.current = { x: event.clientX, y: event.clientY, pulling: false }
    },
    onPointerMove(event: PointerEvent) {
      const from = start.current
      if (!from || from.pulling || Math.hypot(event.clientX - from.x, event.clientY - from.y) < 5) return
      from.pulling = true
      void desktop('drag', 'start')
    },
    onPointerUp(event: PointerEvent) {
      if (start.current && !start.current.pulling) tap(event.clientX, event.clientY)
      end()
    },
    onLostPointerCapture: end,
  }
}
