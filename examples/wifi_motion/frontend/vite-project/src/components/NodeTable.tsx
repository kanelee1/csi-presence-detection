import { roleForMac } from '../config/room'
import { bool, decimal, percent, signed } from '../lib/format'
import type { LinkStatus } from '../types/room'

import { Panel } from './Panel'
import styles from './NodeTable.module.css'

/** Below this the receiver may be saturating, which flattens the variation we measure. */
const RSSI_SATURATION = -35

interface NodeTableProps {
  links: LinkStatus[]
}

export function NodeTable({ links }: NodeTableProps) {
  return (
    <Panel title="TX NODES" note="per-link readings from the receiver">
      <div className={styles.wrap}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th>MAC</th>
              <th>ROLE</th>
              <th>ALIVE</th>
              <th>PRESENT</th>
              <th>MOVING</th>
              <th className={styles.num}>WANDER</th>
              <th className={styles.num}>EXCESS</th>
              <th className={styles.num}>WEIGHT</th>
              <th className={styles.num}>RSSI</th>
            </tr>
          </thead>
          <tbody>
            {links.map((link) => (
              <tr key={link.mac} className={link.alive ? undefined : styles.dead}>
                <td>{link.mac}</td>
                <td>{roleForMac(link.mac)}</td>
                <td className={link.alive ? styles.good : styles.bad}>{bool(link.alive)}</td>
                <td className={link.present ? styles.good : styles.off}>{bool(link.present)}</td>
                <td className={link.moving ? styles.good : styles.off}>{bool(link.moving)}</td>
                <td className={styles.num}>{decimal(link.wander)}</td>
                <td className={styles.num}>{decimal(link.excess)}</td>
                <td className={styles.num}>{percent(link.weight)}</td>
                <td
                  className={`${styles.num} ${
                    link.alive && link.rssi > RSSI_SATURATION ? styles.warn : ''
                  }`}
                >
                  {link.alive ? signed(link.rssi) : '—'}
                </td>
              </tr>
            ))}

            {links.length === 0 ? (
              <tr>
                <td className={styles.empty} colSpan={9}>
                  no links in the current document
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </Panel>
  )
}
