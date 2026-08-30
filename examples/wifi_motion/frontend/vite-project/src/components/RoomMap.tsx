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
    <Panel title="ROOM MAP">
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
          /*
           * Natural size, shrinking only when the column is too narrow. Giving the
           * element a real width (rather than 100%) is also what lets the two-column
           * layout in App.module.css measure the map panel and size its column to it.
           */
          style={{ width: projection.width, maxWidth: '100%' }}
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
          <span>{updatedAt ? clock(updatedAt) : 'waiting for first document'}</span>
        </div>
      </div>
    </Panel>
  )
}
