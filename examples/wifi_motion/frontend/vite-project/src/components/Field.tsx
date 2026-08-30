import type { ReactNode } from 'react'

import styles from './Field.module.css'

/** Semantic colour, separate from the accent. Drives nothing but the value's colour. */
export type Tone = 'default' | 'good' | 'bad' | 'warn' | 'info' | 'muted'

interface FieldProps {
  label: string
  value: ReactNode
  tone?: Tone
}

/** One uppercase label with a value beside it. The top bar is a row of these. */
export function Field({ label, value, tone = 'default' }: FieldProps) {
  return (
    <span className={styles.field}>
      <span className={styles.label}>{label}</span>
      <span className={`${styles.value} ${styles[tone]}`}>{value}</span>
    </span>
  )
}
