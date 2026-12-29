import { LinkButton, PushButton } from '../controls/Buttons'
import { call, desktop } from '../state'
import styles from './SetupCard.module.css'

/** Shown until there is at least one folder to sort files into */
export function SetupCard() {
  return (
    <div className={styles.setup}>
      <h2>Where do you keep your files?</h2>
      <p>
        Pick a folder, such as Documents. New downloads get a suggestion for where in there they belong. Nothing is
        ever moved without asking you first.
      </p>
      <PushButton
        primary
        text="Choose a folder"
        onClick={async () =>
          call('addLibraryFolder', await desktop('pickFolder', 'Where do you keep your files?', ''))
        }
      />
      <LinkButton text="All settings" onClick={() => desktop('openDashboard', 'settings')} />
    </div>
  )
}
