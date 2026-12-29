import { Activity as Kept, type FunctionComponent, useState } from 'react'
import type { Page } from '../../shared/protocol'
import { PlainButton } from '../controls/Buttons'
import { Hints } from '../controls/Hints'
import { showPage, useApp } from '../state'
import { ActivityPage } from './ActivityPage'
import styles from './Dashboard.module.css'
import { DuplicatesPage } from './DuplicatesPage'
import { SettingsPage } from './SettingsPage'

const PAGES: { page: Page; text: string; glyph: string; Content: FunctionComponent }[] = [
  { page: 'activity', text: 'Activity', glyph: '\uE81C', Content: ActivityPage },
  { page: 'duplicates', text: 'Duplicates', glyph: '\uE8C8', Content: DuplicatesPage },
  { page: 'settings', text: 'Settings', glyph: '\uE713', Content: SettingsPage },
]

/** The big window: history, duplicates and settings */
export function Dashboard() {
  const current = useApp('page')
  // A page is made when it's opened for the first time. From then on it stays,
  // with its ticks and where it was scrolled to.
  const [opened, setOpened] = useState([current])
  if (!opened.includes(current)) setOpened([...opened, current])
  return (
    <div className={styles.dashboard}>
      <nav className={styles.nav}>
        {PAGES.map(({ page, text, glyph }) => (
          <PlainButton
            key={page}
            text={text}
            className={page === current ? styles.current : ''}
            onClick={() => showPage(page)}
          >
            <i>{glyph}</i>
            {text}
          </PlainButton>
        ))}
      </nav>
      <main className={styles.page}>
        {PAGES.filter(({ page }) => opened.includes(page)).map(({ page, Content }) => (
          <Kept key={page} mode={page === current ? 'visible' : 'hidden'}>
            <Content />
          </Kept>
        ))}
      </main>
      <Hints />
    </div>
  )
}
