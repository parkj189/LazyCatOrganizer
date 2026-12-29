import type { Card, Entry, Page } from '../../shared/protocol'
import { Banner } from '../controls/Banner'
import { GlyphButton, LinkButton } from '../controls/Buttons'
import { FileIcon } from '../controls/FileIcon'
import { Line } from '../controls/Line'
import { usePause } from '../hooks'
import { call, desktop, useApp } from '../state'
import { FileHeader } from './FileHeader'
import styles from './HomeCard.module.css'

const LINKS: Record<Page, string> = { activity: 'Activity', duplicates: 'Find duplicates', settings: 'Settings' }

/** What's on the card while there is nothing to decide */
export function HomeCard({ thinkingAbout }: { thinkingAbout: Card | null }) {
  return (
    <div className={styles.home}>
      {thinkingAbout ? <Thinking card={thinkingAbout} /> : <Quiet />}
      <div className={styles.links}>
        {(Object.entries(LINKS) as [Page, string][]).map(([page, text]) => (
          <LinkButton key={page} text={text} onClick={() => desktop('openDashboard', page)} />
        ))}
      </div>
    </div>
  )
}

function Thinking({ card }: { card: Card }) {
  return (
    <div className={styles.content}>
      <FileHeader card={card} />
      <div className={styles.track} />
      {/* These hold the place of the suggestion that's on its way. */}
      {[[328, 50], [328, 32], [48, 10], [328, 32], [60, 10], [328, 32]].map(([width, height], index) => (
        <div key={index} className={styles.block} style={{ width, height }} />
      ))}
    </div>
  )
}

function Quiet() {
  const { missing, stranded, reachable } = useApp('status')
  const claude = useApp('claude')
  const { watchFolder } = useApp('options')
  const { recent } = useApp('history')
  // After an undo the next file moves up, right under a second click.
  const [paused, pause] = usePause()
  const settings = { tone: 'warn', link: 'Settings', onLink: () => desktop('openDashboard', 'settings') } as const
  return (
    <div className={styles.content}>
      {claude.needsSettings && (
        <Banner
          {...settings}
          title={claude.text}
          text="Until that's fixed you'll get guesses instead of suggestions."
        />
      )}
      {missing.length > 0 && (
        <Banner
          {...settings}
          title={
            missing.length === 1
              ? "A folder to sort into isn't there"
              : `${missing.length} folders to sort into aren't there`
          }
          paths={missing}
          text={
            !stranded
              ? ''
              : missing.length === 1
                ? "New files wait until it's back."
                : 'New files wait until one of them is back.'
          }
        />
      )}
      {!reachable && <Banner {...settings} title="The folder to watch isn't there" paths={[watchFolder]} />}

      {recent.length ? (
        <>
          <h2 className={styles.title}>Recently filed</h2>
          <div className={styles.recent}>
            {recent.map((entry) => (
              <Recent
                key={entry.id}
                entry={entry}
                paused={paused}
                onUndo={() => {
                  pause()
                  void call('undo', entry.id)
                }}
              />
            ))}
          </div>
        </>
      ) : (
        <div className={styles.nothing}>
          <h2 className={styles.title}>Nothing filed yet</h2>
          <p>Download something, and a suggestion for where to keep it will show up here.</p>
        </div>
      )}
    </div>
  )
}

function Recent({ entry, paused, onUndo }: { entry: Entry; paused: boolean; onUndo: () => void }) {
  return (
    <div className={styles.entry}>
      <FileIcon kind={entry.kind} />
      <div className={styles.words}>
        <Line text={entry.name} cut="middle" />
        <Line text={entry.where} cut="start" className={styles.where} />
      </div>
      <GlyphButton glyph={'\uE838'} text="Show in folder" onClick={() => desktop('reveal', entry.path)} />
      <GlyphButton glyph={'\uE7A7'} text="Undo" disabled={paused} onClick={onUndo} />
      <span className={styles.when}>{entry.when}</span>
    </div>
  )
}
