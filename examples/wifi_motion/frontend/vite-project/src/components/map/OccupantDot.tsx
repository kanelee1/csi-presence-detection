import type { Projection } from '../../lib/coords'
import type { Position } from '../../types/room'

import styles from './map.module.css'

interface OccupantDotProps {
  p: Projection
  /** Absent when the room reads empty, or before the backend publishes a position. */
  position?: Position
}

/**
 * The detected person: a red dot inside a dashed circle showing the confidence radius.
 *
 * Position animates by translating the whole group rather than by animating cx and cy,
 * which browsers handle less consistently. The dashed circle transitions its own radius,
 * because how sure the estimate is changes independently of where it points.
 */
export function OccupantDot({ p, position }: OccupantDotProps) {
  if (!position) return null

  const cx = p.toSvgX(position.x)
  const cy = p.toSvgY(position.y)

  return (
    <g className={styles.occupant} style={{ transform: `translate(${cx}px, ${cy}px)` }}>
      <circle className={styles.radius} cx={0} cy={0} r={p.toSvgLength(position.radius)} />
      <circle className={styles.dot} cx={0} cy={0} r={6} />
    </g>
  )
}
