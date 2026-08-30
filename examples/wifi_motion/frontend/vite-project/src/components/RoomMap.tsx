import { ROOM } from '../config/room'
import { createProjection } from '../lib/coords'
import { clock, metres } from '../lib/format'
import type { RoomDoc } from '../types/room'

import { Field } from './Field'
import { Panel } from './Panel'
import { NodeMarkers } from './map/NodeMarkers'
import { OccupantDot } from './map/OccupantDot'
import { RoomPlan } from './map/RoomPlan'
import styles from './RoomMap.module.css'

// ROOM is a constant, so the projection is built once for the life of the page.
const projection = createProjection(ROOM)

interface RoomMapProps {
  doc: RoomDoc | null
  updatedAt: Date | null
}

export function RoomMap({ doc, updatedAt }: RoomMapProps) {
  const position = doc?.position

  return (
    <Panel title="ROOM MAP" note="metres · origin at the Rx wall">
      <div className={styles.body}>
        <div className={styles.sub}>
          <Field
            label="OCCUPANCY"
            value={doc?.occupied ? 'occupied' : 'empty'}
            tone={doc?.occupied ? 'good' : 'muted'}
          />
          <Field
            label="POSITION"
            value={position ? `${position.x.toFixed(2)}, ${position.y.toFixed(2)}` : '—'}
            tone={position ? 'default' : 'muted'}
          />
          <Field
            label="ERROR RADIUS"
            value={position ? metres(position.radius) : '—'}
            tone={position ? 'default' : 'muted'}
          />
        </div>

        <svg
          className={styles.plan}
          viewBox={projection.viewBox}
          // Capped at its natural size so map text renders about 1:1 with page text.
          style={{ maxWidth: projection.width }}
          role="img"
          aria-label={
            position
              ? `Room plan. Occupant at ${position.x.toFixed(2)}, ${position.y.toFixed(2)} metres.`
              : 'Room plan. No occupant detected.'
          }
        >
          <RoomPlan p={projection} />
          <NodeMarkers p={projection} links={doc?.links ?? []} />
          <OccupantDot p={projection} position={position} />
        </svg>

        <div className={styles.foot}>
          <span>{position ? '' : 'no position in the current document'}</span>
          <span>{updatedAt ? clock(updatedAt) : 'waiting for first document'}</span>
        </div>
      </div>
    </Panel>
  )
}
