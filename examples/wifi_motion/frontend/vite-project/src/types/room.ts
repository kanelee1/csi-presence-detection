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
  /** Firmware static-presence verdict. */
  present: boolean
  /** Firmware motion verdict. */
  moving: boolean
  /** Raw CSI deviation. Can sit slightly below the baseline, so it can be negative. */
  wander: number
  /** wander minus this link's empty-room baseline, clamped at zero. */
  excess: number
  /** Share of the position estimate this link contributed, 0 to 1. */
  weight: number
  /** Received signal strength in dBm. Link health only, never a distance. */
  rssi: number
}

/** Where the locator thinks the occupant is. Metres, origin at the Rx wall corner. */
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
  /** Id of the peer the current document arrived from, if the backend reports one. */
  peerId: string | null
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
