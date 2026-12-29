import type { Plan } from '../../shared/protocol'
import { PushButton } from '../controls/Buttons'
import { FileIcon } from '../controls/FileIcon'
import { Line } from '../controls/Line'
import { List } from '../controls/List'
import { useEscape } from '../hooks'
import { call } from '../state'
import styles from './ApproveAll.module.css'

/** Everything "approve all" is about to do, to look over first. Only what's on the list gets approved. */
export function ApproveAll({ plan: { files, remaining }, onClose }: { plan: Plan; onClose: () => void }) {
  useEscape(onClose)
  return (
    <div className={styles.all}>
      <h2 className={styles.title}>Approve all {files.length} as suggested?</h2>
      {remaining > 0 && (
        <p className={styles.faint}>
          {remaining === 1
            ? 'One file without a clear suggestion stays here.'
            : `${remaining} files without a clear suggestion stay here.`}
        </p>
      )}
      <List className={styles.files} items={files} keyOf={(file) => file.id} itemHeight={42} tabIndex={0}>
        {(file) => (
          <div className={styles.file}>
            <FileIcon kind={file.kind} />
            <div>
              <Line text={file.name} cut="middle" />
              <Line text={file.where} cut="middle" className={styles.faint} />
            </div>
          </div>
        )}
      </List>
      <div className={styles.answer}>
        <PushButton text="Back" onClick={onClose} />
        <PushButton
          primary
          text={`Approve all ${files.length}`}
          onClick={() => {
            void call('approveAll', files.map((file) => file.id))
            onClose()
          }}
        />
      </div>
    </div>
  )
}
