import { ROOM } from '../../config/room'
import type { Projection } from '../../lib/coords'
import type { LinkStatus } from '../../types/room'

import styles from './map.module.css'

interface NodeMarkersProps {
  p: Projection
  links: LinkStatus[]
}

/**
 * The receiver and the four transmitters, green when alive and grey when not.
 *
 * The receiver has no MAC and no link of its own, so it reads as alive whenever any
 * transmitter does. If every link is down, the receiver is the likely cause.
 *
 * Labels sit above each marker and lean toward the middle of the room, which keeps them
 * clear of the walls without needing a per-node nudge.
 */
export function NodeMarkers({ p, links }: NodeMarkersProps) {
  const aliveByMac = new Map(links.map((l) => [l.mac, l.alive]))
  const anyAlive = links.some((l) => l.alive)

  return (
    <g>
      {ROOM.nodes.map((node) => {
        const alive = node.mac === null ? anyAlive : (aliveByMac.get(node.mac) ?? false)
        const cx = p.toSvgX(node.x)
        const cy = p.toSvgY(node.y)
        const onRightHalf = node.x > ROOM.widthM / 2

        return (
          <g key={node.id}>
            {node.kind === 'rx' ? (
              <rect
                className={alive ? styles.nodeAlive : styles.nodeDead}
                x={cx - 7}
                y={cy - 7}
                width={14}
                height={14}
              />
            ) : (
              <circle className={alive ? styles.nodeAlive : styles.nodeDead} cx={cx} cy={cy} r={7} />
            )}

            <text
              className={alive ? styles.labelAlive : styles.labelDead}
              x={cx + (onRightHalf ? -12 : 12)}
              y={cy - 12}
              textAnchor={onRightHalf ? 'end' : 'start'}
            >
              {node.id}
              {alive ? '' : ' down'}
            </text>
          </g>
        )
      })}
    </g>
  )
}
