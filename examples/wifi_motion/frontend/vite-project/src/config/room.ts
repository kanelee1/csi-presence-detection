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

/**
 * One of the nine taped ground-truth spots on the floor.
 *
 * Nothing on the map draws these any more. The data stays because it is the room's
 * ground truth and the recording tools work in terms of it. Delete `spots` and this
 * interface if you are sure the map will never show them again.
 */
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
  /**
   * Grid cells across and down. The map splits the room into this many equal parts on
   * each axis, so every cell is the same size.
   *
   * 4 by 4 puts the grid lines exactly through the taped spot rows and columns, because
   * the spots sit on the quarter points of both axes. Cells come out 0.737 by 0.622 m,
   * close enough to square for a 2.946 by 2.489 room.
   */
  gridCols: number
  gridRows: number
  nodes: NodePlacement[]
  spots: Spot[]
}

/*
 * Re-measured 2026-09-02, after the nodes were moved to the centre-Rx layout. The room
 * is 116 by 98 inches. Each MAC was read off the board it belongs to, so these do not
 * follow g_tx_macs order in csi_recv_slave/main/app_main.c. That order only labels
 * firmware log lines; the Pi and this file both match on MAC, so the mismatch is
 * harmless.
 *
 * Origin is the corner nearest TX2. All four transmitters sit in the corners and the
 * receiver stands in the middle of the floor, about 72 inches from each of them. Every
 * link therefore runs a diagonal, and the four line-of-sight paths leave the receiver
 * 90 degrees apart, one per quadrant.
 *
 * Every coordinate here must match config.json in python/room_locate/. The two files
 * hold the same geometry and nothing checks that they agree.
 */
export const ROOM: RoomConfig = {
  widthM: 2.946,
  heightM: 2.489,

  gridCols: 4,
  gridRows: 4,

  nodes: [
    { id: 'RX', mac: null, x: 1.473, y: 1.245, kind: 'rx' },
    { id: 'TX1', mac: '1a:00:00:00:3d:a8', x: 0.0, y: 2.489, kind: 'tx' },
    { id: 'TX2', mac: '1a:00:00:00:3d:d4', x: 0.0, y: 0.0, kind: 'tx' },
    { id: 'TX3', mac: '1a:00:00:00:c9:60', x: 2.946, y: 2.489, kind: 'tx' },
    { id: 'TX4', mac: '1a:00:00:00:c9:74', x: 2.946, y: 0.0, kind: 'tx' },
  ],

  // Numbered in columns from the high-X wall inwards: 1,2,3 then 4,5,6 then 7,8,9.
  // Within a column the numbers run downwards, 1 at the top. Spot 5 is the room centre,
  // which is where the receiver stands, so it is reached by standing beside the mount.
  spots: [
    { n: 1, x: 2.21, y: 1.867 },
    { n: 2, x: 2.21, y: 1.245 },
    { n: 3, x: 2.21, y: 0.622 },
    { n: 4, x: 1.473, y: 1.867 },
    { n: 5, x: 1.473, y: 1.245 },
    { n: 6, x: 1.473, y: 0.622 },
    { n: 7, x: 0.737, y: 1.867 },
    { n: 8, x: 0.737, y: 1.245 },
    { n: 9, x: 0.737, y: 0.622 },
  ],
}

/** Look up a node's map label from its MAC, for the table. Falls back to the MAC. */
export function roleForMac(mac: string): string {
  return ROOM.nodes.find((n) => n.mac === mac)?.id ?? '?'
}
