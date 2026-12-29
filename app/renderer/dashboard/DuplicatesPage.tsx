import { useEffect, useRef, useState } from 'react'
import type { CopyGroup, CopyOfFile, Duplicates } from '../../shared/protocol'
import { GlyphButton, LinkButton, PushButton } from '../controls/Buttons'
import { Tick } from '../controls/Choices'
import { FileIcon } from '../controls/FileIcon'
import { Line } from '../controls/Line'
import { List } from '../controls/List'
import { call, desktop, useApp } from '../state'
import styles from './DuplicatesPage.module.css'
import { sizeText } from './sizeText'

export function DuplicatesPage() {
  const result = useApp('duplicates')
  const summary = useSummary(result)
  const [ticks, setTicks] = useState({ scan: result.number, paths: copiesIn(result.groups, true) })
  const [confirming, setConfirming] = useState(false)
  const armed = useArmed(confirming)
  const looked = useRef(false)
  const scanning = result.state === 'scanning'
  const removing = result.state === 'removing'

  // Another scan has other results. The same ones with a few copies less keep their ticks.
  if (ticks.scan !== result.number) setTicks({ scan: result.number, paths: copiesIn(result.groups, true) })
  if (scanning && confirming) setConfirming(false)

  useEffect(() => {
    if (!looked.current && result.state === 'idle') void call('scan')
    looked.current = true
    return () => setConfirming(false) // when another page is opened
  }, [])

  const tick = (paths: Set<string>) => setTicks({ ...ticks, paths })
  const chosen = result.groups.flatMap(({ files, size }) =>
    files.filter((file) => ticks.paths.has(file.path)).map(({ path }) => ({ path, size })),
  )
  const extra = result.groups.reduce((sum, { files }) => sum + files.length - 1, 0)

  return (
    <div className={styles.duplicates}>
      <div className={styles.top}>
        <h1>Duplicates</h1>
        <PushButton
          text={scanning ? 'Stop' : 'Scan again'}
          disabled={removing}
          onClick={() => call(scanning ? 'cancelScan' : 'scan')}
        />
      </div>
      <p className={styles.summary}>{[result.note, summary].filter(Boolean).join(' ')}</p>

      <List
        className={styles.groups}
        items={scanning ? [] : result.groups}
        keyOf={(group) => group.files[0]!.path}
        itemHeight={heightOf}
        gap={10}
      >
        {(group) => <Group group={group} chosen={ticks.paths} onChange={tick} />}
      </List>

      {result.groups.length > 0 && !scanning && (
        <div className={styles.bar}>
          <p>
            {removing
              ? 'Moving them to the Recycle Bin…'
              : confirming
                ? `Move ${count(chosen.length)} to the Recycle Bin? Right before that, each one is compared once more with the copy that stays.`
                : `${count(chosen.length)} selected, ${sizeText(chosen.reduce((sum, { size }) => sum + size, 0))}`}
          </p>
          {confirming ? (
            <PushButton text="Cancel" onClick={() => setConfirming(false)} />
          ) : (
            chosen.length < extra && (
              <LinkButton
                text="Tick all copies"
                disabled={removing}
                onClick={() => tick(copiesIn(result.groups, false))}
              />
            )
          )}
          <PushButton
            primary
            text={confirming ? 'Move them' : 'Move to Recycle Bin'}
            disabled={!chosen.length || removing || (confirming && !armed)}
            onClick={() => {
              if (confirming) void call('removeCopies', chosen.map(({ path }) => path))
              setConfirming(!confirming)
            }}
          />
        </div>
      )}
    </div>
  )
}

const heightOf = (group: CopyGroup) => 16 + 34 + 30 * group.files.length

function Group({ group, chosen, onChange }: {
  group: CopyGroup
  chosen: Set<string>
  onChange: (chosen: Set<string>) => void
}) {
  const keeping = group.files.filter((file) => !chosen.has(file.path)).length
  const change = ({ path }: CopyOfFile, unwanted: boolean) => {
    const next = new Set(chosen)
    if (unwanted) next.add(path)
    else next.delete(path)
    onChange(next)
  }
  return (
    <div className={styles.group}>
      <div className={styles.name}>
        <FileIcon kind={group.kind} />
        <Line text={group.name} cut="middle" />
        <span className={styles.faint}>
          {group.files.length} copies, {group.sizeText} each
        </span>
      </div>
      {group.files.map((file) => {
        const unwanted = chosen.has(file.path)
        return (
          <div key={file.path} className={styles.copy}>
            <Tick
              label={`Delete ${file.path}`}
              checked={unwanted}
              disabled={!unwanted && keeping < 2} // one copy always has to stay
              onChange={(unwanted) => change(file, unwanted)}
            />
            <Line text={file.name} cut="middle" className={unwanted ? styles.unwanted : ''} />
            <Line text={file.where} cut="start" className={styles.where} />
            {!unwanted && <span className={styles.stays}>Stays</span>}
            <GlyphButton
              glyph={'\uE838'}
              text="Show in folder"
              className={styles.show}
              onClick={() => desktop('reveal', file.path)}
            />
          </div>
        )
      })}
    </div>
  )
}

/**
 * The copies to tick: those that are surely surplus, or all but the first of each
 * group, which is the filed or oldest one.
 */
function copiesIn(groups: CopyGroup[], onlySurplus: boolean) {
  const copies = groups.flatMap(({ files }) => files.slice(1))
  return new Set(copies.filter((file) => file.surplus || !onlySurplus).map((file) => file.path))
}

/** What the last scan found, or how far this one is */
function useSummary({ state, done, total, groups, files, onlineOnly }: Duplicates) {
  const { missing } = useApp('status')
  const { watchLabel } = useApp('options')
  if (state === 'scanning') return total ? `Comparing files, ${done} of ${total}…` : 'Looking through your folders…'
  if (state === 'idle') return 'Finds identical files in your library folders and in Downloads.'
  return [
    `${count(files)} checked.`,
    groups.length === 1 ? 'One of them has copies.'
      : groups.length ? `${groups.length} of them have copies.` : 'No duplicates.',
    onlineOnly && `Left out because they are only online: ${onlineOnly}.`,
    missing.length &&
      `Not searched because it isn't there: ${missing.map((path) => path.split('\\').pop() || path).join(', ')}.`,
    groups.some((group) => group.files.slice(1).some((file) => file.surplus)) &&
      `Ticked are only copies in ${watchLabel} and ones named like a copy, such as “Report (1)”.`,
  ].filter(Boolean).join(' ')
}

/** Whether the question has been there for a moment, so that a double click isn't taken for the answer */
function useArmed(asking: boolean) {
  const [armed, setArmed] = useState(false)
  useEffect(() => {
    if (!asking) return
    const timer = setTimeout(setArmed, 600, true)
    return () => {
      clearTimeout(timer)
      setArmed(false)
    }
  }, [asking])
  return armed
}

const count = (files: number) => (files === 1 ? '1 file' : `${files.toLocaleString()} files`)
