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
   * each axis, so every cell is the same size. A whole-metre grid cannot be: 3.71 by
   * 2.64 leaves ragged strips against the far walls.
   *
   * 4 by 3 gives cells of 0.93 by 0.88 m, about as square as this room allows. Exact
   * squares are impossible without distorting the room, because 3.71 / 2.64 is not a
   * ratio of small whole numbers. Setting 4 by 4 instead puts the lines through the
   * taped spot rows and columns, at the cost of visibly taller cells.
   */
  gridCols: number
  gridRows: number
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

  gridCols: 4,
  gridRows: 3,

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
