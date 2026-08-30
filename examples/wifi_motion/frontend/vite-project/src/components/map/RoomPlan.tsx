import { ROOM } from '../../config/room'
import { evenDivisions, type Projection } from '../../lib/coords'

import styles from './map.module.css'

/*
 * One tick per gridline, plus both walls. ROOM is a constant, so these are built once.
 * Sharing the same numbers as the gridlines is the point: every label sits exactly where
 * a line meets the axis, so the grid reads as a measuring scale rather than decoration.
 */
const X_TICKS = [0, ...evenDivisions(ROOM.widthM, ROOM.gridCols), ROOM.widthM]
const Y_TICKS = [0, ...evenDivisions(ROOM.heightM, ROOM.gridRows), ROOM.heightM]

interface RoomPlanProps {
  p: Projection
}

/**
 * Walls, grid and axis labels.
 *
 * Nothing here depends on the document, so it never changes once drawn. Keeping it apart
 * from NodeMarkers is what stops the live layer from carrying static geometry.
 */
export function RoomPlan({ p }: RoomPlanProps) {
  const { plot } = p
  const baseline = plot.y + plot.h

  return (
    <g>
      <g className={styles.grid}>
        {evenDivisions(ROOM.widthM, ROOM.gridCols).map((m) => (
          <line key={`vx${m}`} x1={p.toSvgX(m)} y1={plot.y} x2={p.toSvgX(m)} y2={baseline} />
        ))}
        {evenDivisions(ROOM.heightM, ROOM.gridRows).map((m) => (
          <line key={`hz${m}`} x1={plot.x} y1={p.toSvgY(m)} x2={plot.x + plot.w} y2={p.toSvgY(m)} />
        ))}
      </g>

      <rect className={styles.wall} x={plot.x} y={plot.y} width={plot.w} height={plot.h} />

      <g className={styles.axis}>
        {X_TICKS.map((m, i) => (
          <text key={m} x={p.toSvgX(m)} y={baseline + 28} textAnchor="middle">
            {m.toFixed(2)}
            {i === X_TICKS.length - 1 ? ' m' : ''}
          </text>
        ))}

        {Y_TICKS.map((m, i) => (
          <text key={m} x={plot.x - 14} y={p.toSvgY(m) + 4} textAnchor="end">
            {m.toFixed(2)}
            {i === Y_TICKS.length - 1 ? ' m' : ''}
          </text>
        ))}
      </g>
    </g>
  )
}
