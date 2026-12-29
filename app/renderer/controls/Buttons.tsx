import type { ReactNode, Ref } from 'react'
import styles from './Buttons.module.css'

interface Props {
  text: string
  onClick: () => void
  disabled?: boolean
  hint?: string
  className?: string
  ref?: Ref<HTMLButtonElement>
}

/** What all buttons have in common */
export function PlainButton({ text, onClick, disabled, hint, className, ref, children }: Props & { children: ReactNode }) {
  return (
    <button
      ref={ref}
      type="button"
      className={className}
      aria-label={text}
      // Not `disabled`: most are so only for a moment, and that would take the keyboard away from them.
      aria-disabled={disabled}
      data-hint={disabled ? undefined : hint}
      onClick={disabled ? undefined : onClick}
    >
      {children}
    </button>
  )
}

export function PushButton({ primary, glyph, className = '', ...props }: Props & { primary?: boolean; glyph?: string }) {
  return (
    <PlainButton {...props} className={`${styles.push} ${primary ? styles.primary : ''} ${className}`}>
      {glyph && <i>{glyph}</i>}
      {props.text}
    </PlainButton>
  )
}

/** A quiet button that is only text */
export function LinkButton({ small, className = '', ...props }: Props & { small?: boolean }) {
  return (
    <PlainButton {...props} className={`${styles.link} ${small ? styles.small : ''} ${className}`}>
      {props.text}
    </PlainButton>
  )
}

/** A small button that is only an icon. `text` is its name, shown as a hint. */
export function GlyphButton({ glyph, className = '', ...props }: Props & { glyph: string }) {
  return (
    <PlainButton hint={props.text} {...props} className={`${styles.glyph} ${className}`}>
      {glyph}
    </PlainButton>
  )
}
