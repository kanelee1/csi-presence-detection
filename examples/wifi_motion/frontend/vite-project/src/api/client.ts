/*
 * The only place that talks to the network.
 *
 * With VITE_MOCK=1 it returns a fixture instead, so the whole UI runs before the Axum
 * route exists. Once the route is live, add a proxy for /api in vite.config.ts and drop
 * the flag.
 */

import { SCENARIOS, type ScenarioName } from './fixtures'
import type { RoomDoc } from '../types/room'

export const IS_MOCK = import.meta.env.VITE_MOCK === '1'

let scenario: ScenarioName = 'occupied'

export const getScenario = (): ScenarioName => scenario

/** The switcher calls this. The next poll picks it up, so nothing needs re-subscribing. */
export const setScenario = (name: ScenarioName): void => {
  scenario = name
}

/**
 * Map the server's payload onto RoomDoc.
 *
 * Today this is a cast, because no server publishes the shape yet. When the real schema
 * lands, the field renaming goes here and nothing else in the app changes.
 */
function adaptResponse(raw: unknown): RoomDoc {
  return raw as RoomDoc
}

export async function fetchRoom(signal?: AbortSignal): Promise<RoomDoc> {
  if (IS_MOCK) return structuredClone(SCENARIOS[scenario])

  const res = await fetch('/api/room', { signal })
  if (res.status === 503) throw new Error('mesh has not synced a document yet')
  if (!res.ok) throw new Error(`/api/room returned ${res.status}`)
  return adaptResponse(await res.json())
}
