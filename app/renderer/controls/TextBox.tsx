import type { KeyboardEvent, Ref } from 'react'
import styles from './TextBox.module.css'

interface Props {
  /** For screen readers */
  label: string
  value: string
  onChange: (value: string) => void
  onKey?: (event: KeyboardEvent) => void
  onEnter?: () => void
  problem?: string
  placeholder?: string
  glyph?: string
  password?: boolean
  autoFocus?: boolean
  ref?: Ref<HTMLInputElement>
}

export function TextBox({
  label, value, onChange, onKey, onEnter, problem, placeholder, glyph, password, autoFocus, ref, ...aria
}: Props & React.AriaAttributes & { role?: string }) {
  return (
    <span className={`${styles.box} ${problem ? styles.wrong : ''}`}>
      {glyph && <i>{glyph}</i>}
      <input
        {...aria}
        ref={ref}
        type={password ? 'password' : 'text'}
        autoFocus={autoFocus}
        autoComplete="off"
        spellCheck={false}
        aria-label={label}
        aria-invalid={!!problem}
        aria-description={problem || undefined}
        placeholder={placeholder}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          onKey?.(event)
          if (event.key === 'Enter' && !event.nativeEvent.isComposing) onEnter?.()
        }}
      />
    </span>
  )
}
