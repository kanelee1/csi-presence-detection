import { ROOM } from '../../config/room'
import { gridLines, type Projection } from '../../lib/coords'

import styles from './map.module.css'

interface RoomPlanProps {
  p: Projection
}

/**
 * Walls, one-metre grid, axis labels and the nine taped spots.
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
        {gridLines(ROOM.widthM).map((m) => (
          <line key={`vx${m}`} x1={p.toSvgX(m)} y1={plot.y} x2={p.toSvgX(m)} y2={baseline} />
        ))}
        {gridLines(ROOM.heightM).map((m) => (
          <line key={`hz${m}`} x1={plot.x} y1={p.toSvgY(m)} x2={plot.x + plot.w} y2={p.toSvgY(m)} />
        ))}
      </g>

      <rect className={styles.wall} x={plot.x} y={plot.y} width={plot.w} height={plot.h} />

      {ROOM.spots.map((spot) => {
        const cx = p.toSvgX(spot.x)
        const cy = p.toSvgY(spot.y)
        return (
          <g key={spot.n}>
            <line className={styles.spot} x1={cx - 8} y1={cy} x2={cx + 8} y2={cy} />
            <line className={styles.spot} x1={cx} y1={cy - 8} x2={cx} y2={cy + 8} />
            <text className={styles.spotLabel} x={cx + 11} y={cy - 6}>
              {spot.n}
            </text>
          </g>
        )
      })}

      <g className={styles.axis}>
        <text x={plot.x} y={baseline + 28} textAnchor="middle">
          0
        </text>
        <text x={plot.x + plot.w / 2} y={baseline + 28} textAnchor="middle">
          {(ROOM.widthM / 2).toFixed(2)}
        </text>
        <text x={plot.x + plot.w} y={baseline + 28} textAnchor="middle">
          {ROOM.widthM.toFixed(2)} m
        </text>

        <text x={plot.x - 14} y={plot.y + 4} textAnchor="end">
          {ROOM.heightM.toFixed(2)}
        </text>
        <text x={plot.x - 14} y={p.toSvgY(ROOM.heightM / 2) + 4} textAnchor="end">
          {(ROOM.heightM / 2).toFixed(2)}
        </text>
        <text x={plot.x - 14} y={baseline + 4} textAnchor="end">
          0
        </text>
      </g>
    </g>
  )
}
