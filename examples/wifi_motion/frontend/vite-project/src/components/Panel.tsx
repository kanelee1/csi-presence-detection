import type { ReactNode } from 'react'

import styles from './Panel.module.css'

interface PanelProps {
  title: string
  /** Small grey caveat on the right of the header. */
  note?: string
  children: ReactNode
}

/** Bordered box with a header bar. Every panel on the page is one of these. */
export function Panel({ title, note, children }: PanelProps) {
  return (
    <section className={styles.panel}>
      <h2 className={styles.head}>
        <span>{title}</span>
        {note ? <span className={styles.note}>{note}</span> : null}
      </h2>
      {children}
    </section>
  )
}
