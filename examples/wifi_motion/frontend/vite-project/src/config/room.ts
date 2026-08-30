/*
 * Room geometry. Metres only.
 *
 * Inches appear in the physical setup notes and nowhere in code. Moving a node means
 * editing this file, re-recording the empty-room capture, and re-running tune.py. The
 * map follows on its own.
 */

export interface NodePlacement {
  /** Display label on the map. */
  id: string
  /** MAC that identifies this node in RoomDoc.links. Null for the receiver. */
  mac: string | null
  x: number
  y: number
  kind: 'rx' | 'tx'
}

/** One of the nine taped ground-truth spots, for eyeballing the dot during the demo. */
export interface Spot {
  n: number
  x: number
  y: number
}

export interface RoomConfig {
  /** Long dimension, along X. */
  widthM: number
  /** Short dimension, along Y. */
  heightM: number
  nodes: NodePlacement[]
  spots: Spot[]
}

/*
 * MAC order follows g_tx_macs in csi_recv_slave/main/app_main.c. Which physical board is
 * TX3 and which is TX4 has not been confirmed by hand. If the two left-hand links look
 * mirrored across the Y axis during the demo, swap these two MACs first.
 */
export const ROOM: RoomConfig = {
  widthM: 3.71,
  heightM: 2.64,

  nodes: [
    { id: 'RX', mac: null, x: 0.0, y: 1.32, kind: 'rx' },
    { id: 'TX1', mac: '1a:00:00:00:3d:a8', x: 3.71, y: 2.64, kind: 'tx' },
    { id: 'TX2', mac: '1a:00:00:00:3d:d4', x: 3.71, y: 0.0, kind: 'tx' },
    { id: 'TX3', mac: '1a:00:00:00:c9:74', x: 0.51, y: 2.64, kind: 'tx' },
    { id: 'TX4', mac: '1a:00:00:00:c9:60', x: 0.51, y: 0.0, kind: 'tx' },
  ],

  // Numbered in columns starting from the Rx wall: 1,2,3 then 4,5,6 then 7,8,9.
  spots: [
    { n: 1, x: 0.93, y: 1.98 },
    { n: 2, x: 0.93, y: 1.32 },
    { n: 3, x: 0.93, y: 0.66 },
    { n: 4, x: 1.86, y: 1.98 },
    { n: 5, x: 1.86, y: 1.32 },
    { n: 6, x: 1.86, y: 0.66 },
    { n: 7, x: 2.79, y: 1.98 },
    { n: 8, x: 2.79, y: 1.32 },
    { n: 9, x: 2.79, y: 0.66 },
  ],
}

/** Look up a node's map label from its MAC, for the table. Falls back to the MAC. */
export function roleForMac(mac: string): string {
  return ROOM.nodes.find((n) => n.mac === mac)?.id ?? '?'
}
