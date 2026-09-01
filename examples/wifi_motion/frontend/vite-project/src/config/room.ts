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
 * Confirmed against the room on 2026-08-31. Each MAC was read off the board it belongs
 * to, so the TX3 / TX4 question is settled and these no longer follow g_tx_macs order in
 * csi_recv_slave/main/app_main.c. That order only labels firmware log lines; the Pi and
 * this file both match on MAC, so the mismatch is harmless.
 *
 * Origin is the corner nearest TX1. X = 3.71 is therefore the Rx wall, with the receiver
 * halfway along it. TX1 and TX2 sit flat against the x = 0 wall; TX3 and TX4 stand 126
 * inches along X, pulled in from the far corners to leave space for the receiver.
 *
 * Every coordinate here must match config.json in python/room_locate/. The two files
 * hold the same geometry and nothing checks that they agree.
 */
export const ROOM: RoomConfig = {
  widthM: 3.71,
  heightM: 2.64,

  gridCols: 4,
  gridRows: 3,

  nodes: [
    { id: 'RX', mac: null, x: 3.71, y: 1.32, kind: 'rx' },
    { id: 'TX1', mac: '1a:00:00:00:3d:a8', x: 0.0, y: 0.0, kind: 'tx' },
    { id: 'TX2', mac: '1a:00:00:00:3d:d4', x: 0.0, y: 2.64, kind: 'tx' },
    { id: 'TX3', mac: '1a:00:00:00:c9:60', x: 3.2, y: 2.64, kind: 'tx' },
    { id: 'TX4', mac: '1a:00:00:00:c9:74', x: 3.2, y: 0.0, kind: 'tx' },
  ],

  // Numbered in columns starting from the Rx wall: 1,2,3 then 4,5,6 then 7,8,9. The Rx
  // wall is x = 3.71, so 1,2,3 are the x = 2.79 column and 7,8,9 the x = 0.93 one.
  // Within a column the numbers run downwards, 1 at the top.
  spots: [
    { n: 1, x: 2.79, y: 1.98 },
    { n: 2, x: 2.79, y: 1.32 },
    { n: 3, x: 2.79, y: 0.66 },
    { n: 4, x: 1.86, y: 1.98 },
    { n: 5, x: 1.86, y: 1.32 },
    { n: 6, x: 1.86, y: 0.66 },
    { n: 7, x: 0.93, y: 1.98 },
    { n: 8, x: 0.93, y: 1.32 },
    { n: 9, x: 0.93, y: 0.66 },
  ],
}

/** Look up a node's map label from its MAC, for the table. Falls back to the MAC. */
export function roleForMac(mac: string): string {
  return ROOM.nodes.find((n) => n.mac === mac)?.id ?? '?'
}
