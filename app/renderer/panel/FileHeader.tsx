import type { ReactNode } from 'react'
import type { Card } from '../../shared/protocol'
import { FileIcon } from '../controls/FileIcon'
import { Line } from '../controls/Line'
import { useApp } from '../state'
import styles from './FileHeader.module.css'

/** Which file the card is about */
export function FileHeader({ card, children }: { card: Card; children?: ReactNode }) {
  const { waiting } = useApp('status')
  return (
    <div className={styles.header}>
      <FileIcon kind={card.kind} />
      <div className={styles.words}>
        <Line text={card.name} cut="middle" hint className={styles.name} />
        <div className={styles.about}>
          <Line text={card.about + (waiting ? ` · ${waiting} more` : '')} />
          {children}
        </div>
      </div>
    </div>
  )
}
