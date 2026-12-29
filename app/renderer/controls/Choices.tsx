import { useId } from 'react'
import styles from './Choices.module.css'

interface Options<Value> {
  /** What the choice is about, for screen readers */
  label: string
  value: Value
  onChange: (value: Value) => void
}

/** A row of options of which exactly one is chosen */
export function SegmentBar<Value extends string>({
  label, value, onChange, options, className = '',
}: Options<Value> & { options: Record<Value, string>; className?: string }) {
  const name = useId()
  return (
    <div role="radiogroup" aria-label={label} className={`${styles.bar} ${className}`}>
      {(Object.entries(options) as [Value, string][]).map(([option, text]) => (
        <label key={option}>
          <input type="radio" name={name} checked={option === value} onChange={() => onChange(option)} />
          {text}
        </label>
      ))}
    </div>
  )
}

/** The same with one option below the other, and a few words about each */
export function RadioList({ label, value, onChange, options }: Options<string> & {
  options: { id: string; name: string; about: string }[]
}) {
  const name = useId()
  return (
    <div role="radiogroup" aria-label={label} className={styles.radios}>
      {options.map((option) => (
        <label key={option.id}>
          <input type="radio" name={name} checked={option.id === value} onChange={() => onChange(option.id)} />
          {option.name}
          <small>{option.about}</small>
        </label>
      ))}
    </div>
  )
}

interface Switch {
  /** For screen readers */
  label: string
  checked: boolean
  onChange: (checked: boolean) => void
  disabled?: boolean
}

export const Tick = ({ label, onChange, ...props }: Switch) => (
  <input
    {...props}
    type="checkbox"
    className={styles.tick}
    aria-label={label}
    onChange={(event) => onChange(event.target.checked)}
  />
)

export const Toggle = ({ label, onChange, ...props }: Switch) => (
  <input
    {...props}
    type="checkbox"
    role="switch"
    className={styles.toggle}
    aria-label={label}
    onChange={(event) => onChange(event.target.checked)}
  />
)
