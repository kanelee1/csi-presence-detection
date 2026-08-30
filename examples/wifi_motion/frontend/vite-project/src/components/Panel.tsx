import type { ReactNode } from 'react'

import styles from './Panel.module.css'

interface PanelProps {
  title: string
  /** Layout hook for the caller, e.g. a panel that has to fill its column. */
  className?: string
  children: ReactNode
}

/** Bordered box with a header bar. Every panel on the page is one of these. */
export function Panel({ title, className, children }: PanelProps) {
  return (
    <section className={[styles.panel, className].filter(Boolean).join(' ')}>
      <h2 className={styles.head}>{title}</h2>
      {children}
    </section>
  )
}
