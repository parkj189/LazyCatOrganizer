import { type ReactNode, useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { Action, Card, Choice, Plan, Problems, Suggestion } from '../../shared/protocol'
import { Banner } from '../controls/Banner'
import { LinkButton, PushButton } from '../controls/Buttons'
import { SegmentBar } from '../controls/Choices'
import { TextBox } from '../controls/TextBox'
import { call, desktop, useApp } from '../state'
import { ApproveAll } from './ApproveAll'
import { FileHeader } from './FileHeader'
import { FolderBox } from './FolderBox'
import styles from './ReviewCard.module.css'

const ACTIONS: Record<Action, string> = { move: 'Folder', new: 'New folder', delete: 'Recycle Bin' }

/** The form as it's filled in with a suggestion */
const filledIn = (suggestion: Suggestion) => ({
  number: suggestion.number,
  suggested: suggestion.folder,
  action: suggestion.action,
  folder: suggestion.folder,
  subfolder: suggestion.subfolder,
  filename: suggestion.filename,
  renameTo: suggestion.renameTo,
  renaming: suggestion.renameTo !== '',
  picking: false,
  /** Whether the user has tried to approve it, which is when mistakes begin to matter */
  tried: false,
  problems: {} as Problems,
})
type Form = ReturnType<typeof filledIn>

const choiceIn = (form: Form): Choice => ({
  action: form.action,
  folder: form.folder.path,
  subfolder: form.subfolder,
  filename: form.filename,
  renameTo: form.renaming ? form.renameTo : '',
})

/** One suggestion: where the file should go, and everything needed to change that */
export function ReviewCard({ card, suggestion }: { card: Card; suggestion: Suggestion }) {
  const { sureCount } = useApp('status')
  const { needsSettings } = useApp('claude')
  const [form, setForm] = useState(() => filledIn(suggestion))
  const [listed, setListed] = useState<Plan | null>(null)
  const [settled, setSettled] = useState(0)
  const page = useRef<HTMLDivElement>(null)
  const fields = useRef<{ [Field in keyof Problems]: HTMLElement | null }>({})
  const { number } = suggestion
  const { action, folder, renaming, problems } = form
  const change = (news: Partial<Form>) => setForm((form) => ({ ...form, ...news }))

  if (form.number !== number) setForm(filledIn(suggestion))
  else if (form.suggested.path !== suggestion.folder.path)
    // It has another name now.
    change({ suggested: suggestion.folder, folder: folder.path === form.suggested.path ? suggestion.folder : folder })

  useLayoutEffect(() => {
    page.current!.scrollTop = 0
    // What's still being typed is meant for the file before.
    const active = document.activeElement
    if (active instanceof HTMLInputElement && active.type === 'text') active.blur()
  }, [number])

  // The next card can appear right under the pointer, and so can this one when the list
  // closes. Until it has been there for a moment, a second click must not answer it unseen.
  useEffect(() => {
    const timer = setTimeout(setSettled, 450, number)
    return () => clearTimeout(timer)
  }, [number, listed])
  const closeList = () => {
    setListed(null)
    setSettled(0)
  }
  const usable = settled === number && !suggestion.busy

  const input = JSON.stringify(choiceIn(form))
  useEffect(() => {
    if (!form.tried) return
    let latest = true
    void call('check', JSON.parse(input) as Choice).then((problems) => latest && change({ problems }))
    return () => void (latest = false)
  }, [form.tried, input])

  async function approve() {
    if (!usable) return
    const problems = await call('approve', card.id, choiceIn(form))
    const [wrong] = (['folder', 'subfolder', 'renameTo', 'filename'] as const).filter((field) => problems[field])
    if (!wrong) return
    setForm((form) => (form.number === number ? { ...form, tried: true, problems } : form))
    fields.current[wrong]?.focus()
    fields.current[wrong]?.scrollIntoView({ block: 'nearest' })
  }

  const field = (name: keyof Problems) => (element: HTMLElement | null) => void (fields.current[name] = element)
  const box = (name: 'subfolder' | 'filename' | 'renameTo') => ({
    ref: field(name),
    value: form[name],
    problem: problems[name],
    onChange: (text: string) => change({ [name]: text }),
    onEnter: approve,
  })
  const twin = suggestion.original !== ''
  const guess = suggestion.source === 'offline'

  return (
    <>
      <div className={styles.review} hidden={listed !== null}>
        <FileHeader card={card}>
          {sureCount > 1 && (
            <LinkButton
              small
              text={`Approve all ${sureCount}`}
              disabled={!usable}
              onClick={async () => setListed(await call('plan'))}
            />
          )}
        </FileHeader>

        <div ref={page} className={styles.page}>
          {suggestion.error && <Banner tone="bad" title="That didn't work" text={suggestion.error} />}
          {twin ? (
            <Banner
              tone="warn"
              title="You already have this exact file"
              text={suggestion.originalLabel}
              link="Show"
              onLink={() => desktop('reveal', suggestion.original)}
            />
          ) : guess ? (
            <Banner
              tone="warn"
              title="Only a guess"
              text={suggestion.reason}
              link={needsSettings ? 'Settings' : 'Ask again'}
              onLink={() => (needsSettings ? desktop('openDashboard', 'settings') : call('askAgain', card.id))}
            />
          ) : (
            (suggestion.reason || !suggestion.sure) && (
              <Banner
                tone={suggestion.sure ? 'plain' : 'warn'}
                title={suggestion.sure ? '' : 'Not sure about this one'}
                text={suggestion.reason}
              />
            )
          )}

          <SegmentBar
            label="What to do with it"
            options={ACTIONS}
            value={action}
            onChange={(action) => change({ action })}
          />

          {action === 'delete' ? (
            <p className={styles.note}>
              {twin
                ? 'This copy goes to the Recycle Bin. The other one stays where it is.'
                : 'The file goes to the Recycle Bin. You can still undo that.'}
            </p>
          ) : (
            <>
              <Heading text={action === 'move' ? 'Move to' : 'Make a folder in'}>
                {/* Only for folders the app made itself */}
                {action === 'move' && !renaming && folder.path && folder.own && (
                  <LinkButton
                    small
                    text="Rename this folder"
                    onClick={() => change({ renameTo: folder.path.split('\\').pop(), renaming: true })}
                  />
                )}
              </Heading>
              <FolderBox
                ref={field('folder')}
                label={action === 'move' ? 'Move to' : 'Make a folder in'}
                folder={folder}
                problem={problems.folder}
                open={form.picking}
                onOpen={(picking) => change({ picking })}
                onPick={(picked) =>
                  change({ folder: picked, renaming: renaming && (action === 'new' || picked.path === folder.path) })
                }
              />
              {action === 'new' ? (
                <>
                  <Heading text="Called (use / for a folder in a folder)" />
                  <TextBox {...box('subfolder')} label="Name of the new folder" placeholder="Finance/Invoices" />
                </>
              ) : (
                renaming && (
                  <>
                    <Heading text="And rename that folder to" />
                    <TextBox {...box('renameTo')} label="New name for the folder" />
                  </>
                )
              )}
              <Problem text={problems.folder ?? problems.subfolder ?? problems.renameTo} />

              <Heading text="File name" />
              <TextBox {...box('filename')} label="File name" />
              <Problem text={problems.filename} />
            </>
          )}
        </div>

        <div className={styles.answer}>
          <PushButton
            text="Skip"
            hint="Leave the file where it is"
            disabled={!usable}
            onClick={() => call('skip', card.id)}
          />
          <PushButton primary text="Approve" disabled={!usable} onClick={approve} />
        </div>
      </div>
      {listed && <ApproveAll plan={listed} onClose={closeList} />}
    </>
  )
}

const Heading = ({ text, children }: { text: string; children?: ReactNode }) => (
  <div className={styles.heading}>
    {text}
    {children}
  </div>
)

/** What's wrong with the field above it. Takes no space when all is well. */
export const Problem = ({ text }: { text: string | undefined }) => text && <p className={styles.problem}>{text}</p>
