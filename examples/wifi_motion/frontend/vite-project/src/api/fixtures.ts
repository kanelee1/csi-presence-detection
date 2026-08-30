/*
 * Canned documents for building without a backend.
 *
 * These are the shape the backend has to produce, so they double as the written spec.
 * Numbers are internally consistent on purpose: excess is wander minus a baseline
 * clamped at zero, and weights across live links sum to 1.
 */

import type { LinkStatus, MeshInfo, RoomDoc } from '../types/room'

const MAC = {
  tx1: '1a:00:00:00:3d:a8',
  tx2: '1a:00:00:00:3d:d4',
  tx3: '1a:00:00:00:c9:74',
  tx4: '1a:00:00:00:c9:60',
}

function link(
  mac: string,
  wander: number,
  excess: number,
  weight: number,
  rssi: number,
  flags: { alive?: boolean; present?: boolean; moving?: boolean } = {},
): LinkStatus {
  return {
    mac,
    alive: flags.alive ?? true,
    present: flags.present ?? false,
    moving: flags.moving ?? false,
    wander,
    excess,
    weight,
    rssi,
  }
}

const dead = (mac: string): LinkStatus =>
  link(mac, 0, 0, 0, 0, { alive: false, present: false, moving: false })

const MESH: MeshInfo = {
  nodeId: '5c3skgheoi32fj3940a71b2c8d5e6f0918273645a9b0c1d2e3f4a5b6c7d8e958cc',
  peerId: '8f3ca19d4b7e2c60d5a819f3e7b2c4d60a1b2c3d4e5f60718293a4b5c6d7e8f90',
  peers: 1,
  connected: true,
  sourceNode: 'pi-room-a',
  schema: 1,
}

/** Occupant toward the far corner, TX1 and TX2 dominating. */
export const occupied: RoomDoc = {
  roomId: 'conf-room-a',
  t: 351_498_442,
  occupied: true,
  position: { x: 2.35, y: 1.05, radius: 0.55 },
  links: [
    link(MAC.tx1, 0.014103, 0.010954, 0.34, -52, { present: true }),
    link(MAC.tx2, 0.020714, 0.017565, 0.55, -49, { present: true, moving: true }),
    link(MAC.tx3, 0.003812, 0.000663, 0.02, -37),
    link(MAC.tx4, 0.006901, 0.003752, 0.09, -44),
  ],
  mesh: MESH,
}

/** Second position, so the dot has somewhere to glide to. Verifies the transition. */
export const occupiedFar: RoomDoc = {
  ...occupied,
  t: 351_502_180,
  position: { x: 1.1, y: 1.9, radius: 0.42 },
  links: [
    link(MAC.tx1, 0.005204, 0.002055, 0.07, -52),
    link(MAC.tx2, 0.004417, 0.001268, 0.04, -49),
    link(MAC.tx3, 0.026308, 0.023159, 0.71, -37, { present: true, moving: true }),
    link(MAC.tx4, 0.008613, 0.005464, 0.18, -44, { present: true }),
  ],
}

/** Nobody home. No position at all, which is what the map must survive. */
export const empty: RoomDoc = {
  roomId: 'conf-room-a',
  t: 351_510_004,
  occupied: false,
  links: [
    link(MAC.tx1, 0.003149, 0, 0, -52),
    link(MAC.tx2, 0.003602, 0, 0, -49),
    link(MAC.tx3, 0.003149, 0, 0, -37),
    link(MAC.tx4, 0.003149, 0, 0, -44),
  ],
  mesh: MESH,
}

/** TX4 down. Weights redistribute and the confidence radius widens. */
export const linkDown: RoomDoc = {
  roomId: 'conf-room-a',
  t: 351_515_733,
  occupied: true,
  position: { x: 2.35, y: 1.05, radius: 0.78 },
  links: [
    link(MAC.tx1, 0.014103, 0.010954, 0.37, -52, { present: true }),
    link(MAC.tx2, 0.020714, 0.017565, 0.61, -49, { present: true, moving: true }),
    link(MAC.tx3, 0.003812, 0.000663, 0.02, -37),
    dead(MAC.tx4),
  ],
  mesh: { ...MESH, peers: 0, connected: false, peerId: null },
}

export const SCENARIOS = { occupied, occupiedFar, empty, linkDown }

export type ScenarioName = keyof typeof SCENARIOS
