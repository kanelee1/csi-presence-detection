import { shortId } from '../lib/format'
import type { RoomDoc } from '../types/room'

import { Field } from './Field'
import styles from './TopBar.module.css'

interface TopBarProps {
  doc: RoomDoc | null
  /** Last poll failure. The bar keeps showing the previous document underneath it. */
  error: string | null
}

export function TopBar({ doc, error }: TopBarProps) {
  const mesh = doc?.mesh

  return (
    <header className={styles.bar}>
      <Field label="ROOM" value={doc?.roomId ?? '—'} tone={doc ? 'info' : 'muted'} />
      <Field label="SOURCE" value={mesh?.sourceNode ?? '—'} tone={mesh ? 'info' : 'muted'} />
      <Field label="NODE ID" value={mesh ? shortId(mesh.nodeId) : '—'} />
      <Field label="PEER ID" value={mesh?.peerId ? shortId(mesh.peerId) : '—'} />
      <Field label="PEERS" value={mesh?.peers ?? '—'} />
      <Field
        label="CONNECTED"
        value={mesh ? String(mesh.connected) : '—'}
        tone={mesh?.connected ? 'good' : 'bad'}
      />

      {error ? <Field label="ERROR" value={error} tone="bad" /> : null}
    </header>
  )
}
