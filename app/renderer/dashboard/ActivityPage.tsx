import { useEffect, useState } from 'react'
import type { Entry } from '../../shared/protocol'
import { GlyphButton, PushButton } from '../controls/Buttons'
import { FileIcon } from '../controls/FileIcon'
import { Line } from '../controls/Line'
import { List } from '../controls/List'
import { useVisible } from '../hooks'
import { call, desktop, useApp } from '../state'
import styles from './ActivityPage.module.css'

/** Everything that has been filed, newest first */
export function ActivityPage() {
  const { revision } = useApp('history')
  const visible = useVisible()
  const [entries, setEntries] = useState<Entry[] | null>(null)
  useEffect(() => {
    if (!visible) return // no work for a page nobody sees
    let latest = true
    void call('history').then((entries) => latest && setEntries(entries))
    return () => void (latest = false)
  }, [revision, visible])
  return (
    <div className={styles.activity}>
      <h1>Activity</h1>
      {entries?.length === 0 && <p className={styles.nothing}>Nothing has been filed yet.</p>}
      <List className={styles.list} items={entries ?? []} keyOf={(entry) => entry.id} itemHeight={62}>
        {(entry, index) => <Row entry={entry} first={index === 0} />}
      </List>
    </div>
  )
}

function Row({ entry, first }: { entry: Entry; first: boolean }) {
  const where = entry.undone ? 'Undone' : entry.where
  const note = entry.problem
    ? `Couldn't undo. ${entry.problem}`
    : (entry.oldName ? `Was ${entry.oldName}. ` : '') + entry.reason
  return (
    <div className={`${styles.row} ${first ? '' : styles.line}`}>
      <div className={styles.entry} style={{ opacity: entry.undone ? 0.55 : 1 }}>
        <FileIcon kind={entry.kind} />
        <div className={styles.words}>
          <div className={styles.what}>
            <Line text={entry.name} cut="middle" className={styles.name} />
            {/* This has what the name leaves, but never less than a bit. */}
            <span className={styles.where} style={{ minWidth: `min(${where.length}ch, 12cqw)` }}>
              <Line text={where} className={entry.action === 'failed' ? styles.bad : ''} />
            </span>
          </div>
          <Line text={note} hint className={`${styles.note} ${entry.problem ? styles.bad : ''}`} />
        </div>
        <GlyphButton
          glyph={'\uE838'}
          text="Show in folder"
          className={styles.show}
          onClick={() => desktop('reveal', entry.path)}
        />
        <span className={styles.when}>{entry.when}</span>
        <span className={styles.undo}>
          {entry.undoable && <PushButton text="Undo" onClick={() => call('undo', entry.id)} />}
        </span>
      </div>
    </div>
  )
}
