import { type ReactNode, useEffect, useEffectEvent, useRef, useState } from 'react'
import type { Theme } from '../../shared/protocol'
import { GlyphButton, LinkButton, PushButton } from '../controls/Buttons'
import { RadioList, SegmentBar, Toggle } from '../controls/Choices'
import { Line } from '../controls/Line'
import { TextBox } from '../controls/TextBox'
import { usePause } from '../hooks'
import { call, desktop, useApp } from '../state'
import styles from './SettingsPage.module.css'

const THEMES: Record<Theme, string> = { system: 'Like Windows', light: 'Light', dark: 'Dark' }

export function SettingsPage() {
  const options = useApp('options')
  return (
    <div className={styles.settings}>
      <div className={styles.content}>
        <h1>Settings</h1>
        <Folders />
        <Claude />
        <h2>Behaviour</h2>
        <Setting
          title="Open the panel when a file needs an answer"
          about="Otherwise you get a notification. Full-screen apps are never interrupted."
        >
          <Toggle
            label="Open the panel when a file needs an answer"
            checked={options.popup}
            onChange={(checked) => call('setOption', 'popup', checked)}
          />
        </Setting>
        <Setting title="Start with Windows" about="Waits in the tray until something is downloaded.">
          <Toggle
            label="Start with Windows"
            checked={options.autostart}
            onChange={(checked) => call('setOption', 'autostart', checked)}
          />
        </Setting>
        <Setting title="Appearance">
          <SegmentBar
            label="Appearance"
            className={styles.themes}
            options={THEMES}
            value={options.theme}
            onChange={(theme) => call('setOption', 'theme', theme)}
          />
        </Setting>
        <div className={styles.end}>
          Version {options.version}
          <LinkButton text="Open the log folder" onClick={() => desktop('openLogs')} />
        </div>
      </div>
    </div>
  )
}

function Folders() {
  const { watchFolder, libraryFolders } = useApp('options')
  // After removing a folder the next one moves up, right under a second click.
  const [paused, pause] = usePause()
  return (
    <>
      <h2>Folders</h2>
      <Setting title="Watch for new files in" about={watchFolder}>
        <PushButton
          text="Change"
          onClick={async () =>
            call('setWatchFolder', await desktop('pickFolder', 'Watch this folder for new files', watchFolder))
          }
        />
      </Setting>
      {libraryFolders.map((folder) => (
        <Setting key={folder} title="Sort into" about={folder}>
          <GlyphButton
            glyph={'\uE711'}
            text="Stop using this folder"
            disabled={paused}
            onClick={() => {
              pause()
              void call('removeLibraryFolder', folder)
            }}
          />
        </Setting>
      ))}
      <PushButton
        glyph={'\uE710'}
        text="Add a folder to sort into"
        onClick={async () =>
          call('addLibraryFolder', await desktop('pickFolder', 'Sort files into this folder', ''))
        }
      />
    </>
  )
}

function Claude() {
  const { hasKey, signIn, model, models } = useApp('options')
  const { state, text } = useApp('claude')
  const [replacing, setReplacing] = useState(false)
  const [key, setKey] = useState('')
  const [problem, setProblem] = useState('')
  const box = useRef<HTMLInputElement>(null)
  // Whether Claude works without a key of the app's own
  const borrowed = !hasKey && signIn && state === 'ok'

  const look = useEffectEvent(() => {
    if (!hasKey && signIn && state === '') void call('checkClaude')
  })
  useEffect(() => look(), [])

  async function save() {
    const problem = await call('saveKey', key)
    setProblem(problem)
    if (problem) return box.current?.focus()
    setKey('')
    setReplacing(false)
  }

  return (
    <>
      <h2>Claude</h2>
      <Setting
        title="API key"
        about={
          hasKey
            ? 'Kept in Windows Credential Manager.'
            : borrowed
              ? 'None saved. The app uses the sign-in to Claude it found on this computer.'
              : 'Without a key, suggestions are only guesses based on folder names.'
        }
      >
        {hasKey && !replacing && (
          <>
            <PushButton text="Replace" onClick={() => setReplacing(true)} />
            <PushButton text="Remove" onClick={async () => setProblem(await call('removeKey'))} />
          </>
        )}
        {borrowed && <PushButton text="Don't use it" onClick={() => call('setOption', 'signIn', false)} />}
        {!hasKey && !signIn && (
          <PushButton
            text="Look for a sign-in"
            hint="Use the one other programs on this computer have for Claude, if there is one"
            onClick={() => call('setOption', 'signIn', true)}
          />
        )}
      </Setting>
      {(!hasKey || replacing) && (
        <div className={styles.key}>
          <TextBox
            ref={box}
            password
            autoFocus={replacing}
            label="Paste your key from platform.claude.com"
            placeholder="Paste your key from platform.claude.com"
            problem={problem}
            value={key}
            onChange={(key) => {
              setKey(key)
              setProblem('')
            }}
            onEnter={save}
          />
          <PushButton primary text="Save" disabled={!key.trim()} onClick={save} />
          {replacing && (
            <PushButton
              text="Cancel"
              onClick={() => {
                setReplacing(false)
                setProblem('')
                setKey('')
              }}
            />
          )}
        </div>
      )}
      {problem && <p className={styles.problem}>{problem}</p>}
      <div className={styles.connection}>
        <p className={state === 'ok' ? styles.good : ['', 'checking'].includes(state) ? '' : styles.bad}>
          {text || 'Not checked yet.'}
        </p>
        <LinkButton
          text="Check the connection"
          disabled={state === 'checking'}
          onClick={() => call('checkClaude')}
        />
      </div>
      <RadioList
        label="Model"
        options={models}
        value={model}
        onChange={(model) => call('setOption', 'model', model)}
      />
    </>
  )
}

/** A setting: what it is on the left, the control for it on the right */
function Setting({ title, about, children }: { title: string; about?: string; children: ReactNode }) {
  return (
    <div className={styles.setting}>
      <div className={styles.words}>
        <Line text={title} cut="middle" />
        {about && <p>{about}</p>}
      </div>
      {children}
    </div>
  )
}
