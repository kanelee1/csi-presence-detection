/*
 * The document this UI renders.
 *
 * NOTE: no backend publishes this shape yet. It is the union of two producers:
 *
 *   mac, alive, present, moving, wander, rssi   ESP frame (peat-room-node/src/frame.rs)
 *   excess, weight, x, y, radius                room_locate.py output
 *
 * The Rust RoomStatus that ships today (peat-room-node/src/peat.rs) carries neither the
 * per-link detail nor the position. When the real schema lands, this file and
 * `adaptResponse` in api/client.ts are the only two places that change.
 */

/** One transmitter link, as measured by the receiver and weighted by the locator. */
export interface LinkStatus {
  /** Transmitter MAC, e.g. "1a:00:00:00:3d:a8". Stable per device. */
  mac: string
  /** Firmware liveness flag for this link. */
  alive: boolean
  /*
   * The firmware also sends `present` and `moving`, and they are deliberately not here.
   * room_locate.py drops them, nothing downstream reads them, and they are thresholded
   * versions of `wander` with the threshold left out of the document. `moving` rides on
   * jitter, which the firmware recomputes at 10 Hz, so polling at 2 Hz would sample it
   * more or less at random. Both are still in every record.py capture.
   */
  /** Raw CSI deviation. Can sit slightly below the baseline, so it can be negative. */
  wander: number
  /** wander minus this link's empty-room baseline, clamped at zero. */
  excess: number
  /** Share of the position estimate this link contributed, 0 to 1. */
  weight: number
  /** Received signal strength in dBm. Link health only, never a distance. */
  rssi: number
}

/** Where the locator thinks the occupant is. Metres, origin at the corner nearest TX1. */
export interface Position {
  x: number
  y: number
  /** Confidence radius in metres. Wide means the weights were spread evenly. */
  radius: number
}

/** Peat mesh identity and connectivity, for the top bar. */
export interface MeshInfo {
  /** This node's Ed25519 id, hex. Shown truncated. */
  nodeId: string
  /*
   * There is deliberately no peer id here. The mesh reconciles state rather than sending
   * messages, so a synced document carries no record of which peer delivered it. If the
   * provenance of a document is ever wanted, the publishing node has to stamp its own id
   * into the payload; it cannot be recovered on this side.
   */
  /** Count of currently connected peers. */
  peers: number
  connected: boolean
  /** Human-readable name of the publishing node, e.g. "pi-room-a". */
  sourceNode: string
}

export interface RoomDoc {
  roomId: string
  /**
   * Milliseconds since the receiving ESP booted. NOT a wall clock, and it resets to zero
   * on every reset. Never render this as a time.
   */
  t: number
  occupied: boolean
  /** Absent until the backend publishes a position. The map handles both cases. */
  position?: Position
  links: LinkStatus[]
  mesh: MeshInfo
}
