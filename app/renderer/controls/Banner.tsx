import styles from './Banner.module.css'
import { LinkButton } from './Buttons'
import { Line } from './Line'

interface Props {
  tone?: 'plain' | 'warn' | 'bad'
  title?: string
  /** A line each, and the first three are enough. */
  paths?: string[]
  text?: string
  link?: string
  onLink?: () => void
}

export function Banner({ tone = 'plain', title, paths = [], text, link, onLink = () => {} }: Props) {
  return (
    <div className={`${styles.banner} ${styles[tone]} ${link ? styles.linked : ''}`}>
      <div className={styles.words}>
        {title && <p className={styles.title}>{title}</p>}
        {paths.slice(0, 3).map((path) => (
          <Line key={path} text={path} cut="middle" hint />
        ))}
        {text && (
          <p className={styles.text} data-hint={text} data-hint-if="cut">
            {text}
          </p>
        )}
      </div>
      {link && <LinkButton text={link} onClick={onLink} />}
    </div>
  )
}
