import { Panel } from './Panel'
import styles from './EventLog.module.css'

/*
 * Shell only. Nothing derives events yet.
 *
 * The plan when it gets wired up: a pure `diffStatus(prev, next) -> LogEvent[]` in lib/,
 * called from a `useEventLog` hook that keeps a bounded list. Events come from comparing
 * consecutive documents, not from a second endpoint, so this needs no backend work.
 */
export function EventLog() {
  return (
    <Panel className={styles.panel} title="EVENT LOG">
      <div className={styles.body}>
        <p className={styles.placeholder}>no events</p>
      </div>
    </Panel>
  )
}
