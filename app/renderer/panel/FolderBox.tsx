import { type KeyboardEvent, type Ref, useEffect, useEffectEvent, useId, useLayoutEffect, useRef, useState } from 'react'
import type { Folder, Match } from '../../shared/protocol'
import { PlainButton } from '../controls/Buttons'
import { Line } from '../controls/Line'
import { List, type ListHandle } from '../controls/List'
import { TextBox } from '../controls/TextBox'
import { call, useApp } from '../state'
import styles from './FolderBox.module.css'

const ROW = 44

interface Props {
  /** For screen readers */
  label: string
  folder: Folder
  problem?: string
  onPick: (folder: Folder) => void
  open: boolean
  onOpen: (open: boolean) => void
  ref?: Ref<HTMLButtonElement>
}

/** Shows the chosen folder. Clicking it opens a searchable list of all of them. */
export function FolderBox({ label, folder, problem, onPick, open, onOpen, ref }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const text = folder.path ? folder.label : 'Pick a folder'
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key !== 'ArrowDown') return
    event.preventDefault()
    onOpen(true)
  }
  return (
    <div ref={box} className={styles.place} onKeyDown={onKeyDown}>
      <PlainButton
        ref={ref}
        text={`${label}: ${text}`}
        hint={open ? '' : folder.path}
        className={`${styles.box} ${problem ? styles.wrong : ''}`}
        onClick={() => onOpen(true)}
      >
        <Line text={text} cut="start" />
        <i>{'\uE70D'}</i>
      </PlainButton>
      {open && (
        <Picker
          chosen={folder.path}
          place={() => box.current!.getBoundingClientRect()}
          onPick={onPick}
          onClose={() => onOpen(false)}
        />
      )}
    </div>
  )
}

function Picker({ chosen, place, onPick, onClose }: {
  chosen: string
  place: () => DOMRect
  onPick: (folder: Folder) => void
  onClose: () => void
}) {
  const popup = useRef<HTMLDivElement>(null)
  const search = useRef<HTMLInputElement>(null)
  const list = useRef<ListHandle>(null)
  const names = useId()
  const { revision } = useApp('folders')
  const [query, setQuery] = useState('')
  const [matches, setMatches] = useState<Match[] | null>(null)
  const [aim, setAim] = useState(chosen) // the folder that Enter would pick
  // If it isn't there, that's the first one, which is the best match.
  const current = Math.max(0, matches?.findIndex((match) => match.path === aim) ?? 0)

  useEffect(() => {
    let latest = true
    void call('matchFolders', query).then((matches) => latest && setMatches(matches))
    return () => void (latest = false)
  }, [query, revision])

  const appear = useEffectEvent(() => {
    // Set once, so that the list doesn't jump around while searching.
    const { left, top, width } = place()
    const size = { width: Math.max(width, 300), height: Math.min(300, 54 + Math.max(2, matches!.length) * ROW) }
    Object.assign(popup.current!.style, {
      width: `${size.width}px`,
      height: `${size.height}px`,
      left: `${Math.max(10, Math.min(left, innerWidth - size.width - 10))}px`,
      top: `${Math.max(10, Math.min(top - 4, innerHeight - size.height - 10))}px`,
    })
    popup.current!.showPopover()
    search.current!.focus()
    void call('refreshFolders')
  })
  const known = matches !== null
  useLayoutEffect(() => {
    if (known) appear()
  }, [known])
  useLayoutEffect(() => {
    if (matches?.length) list.current!.reveal(current)
  }, [matches, current])

  const pick = (match: Match | undefined) => {
    if (!match || !popup.current) return
    popup.current.hidePopover() // gives the keyboard back to the box
    onPick(match)
  }
  const onEnter = async () => {
    // What has just been typed may not have arrived on the list yet.
    const matches = await call('matchFolders', query)
    pick(matches.find((match) => match.path === aim) ?? matches[0])
  }
  const onKey = (event: KeyboardEvent) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key]
    if (!step || !matches) return
    event.preventDefault()
    setAim(matches[Math.max(0, Math.min(current + step, matches.length - 1))]?.path ?? '')
  }

  if (!matches) return null
  return (
    <div
      ref={popup}
      popover="auto"
      className={styles.popup}
      // The event after it, `toggle`, takes so long that the next key could get lost.
      onBeforeToggle={(event) => event.newState === 'closed' && setTimeout(onClose)}
      onKeyDown={(event) => event.stopPropagation()}
    >
      <TextBox
        ref={search}
        role="combobox"
        aria-expanded
        aria-controls={names}
        aria-activedescendant={matches.length ? `${names}-${current}` : undefined}
        glyph={'\uE721'}
        label="Search your folders"
        placeholder="Search your folders"
        value={query}
        onChange={(query) => {
          setQuery(query)
          setAim('')
        }}
        onKey={onKey}
        onEnter={onEnter}
      />
      {matches.length === 0 && <p className={styles.none}>No folder matches.</p>}
      <List
        id={names}
        role="listbox"
        aria-label="Folders"
        handle={list}
        className={styles.rows}
        items={matches}
        keyOf={(match) => match.path}
        itemHeight={ROW}
      >
        {(match, index) => (
          <div
            id={`${names}-${index}`}
            role="option"
            aria-selected={match.path === chosen}
            className={`${styles.row} ${index === current ? styles.current : ''}`}
            data-hint={match.path}
            onClick={() => pick(match)}
          >
            <Line text={match.short} cut="middle" />
            <Line text={match.root ? 'Library folder' : match.parent} cut="start" className={styles.parent} />
          </div>
        )}
      </List>
    </div>
  )
}
