import { useEffect, useState } from 'react'

import { fetchRoom } from '../api/client'
import type { RoomDoc } from '../types/room'

export interface RoomStatus {
  doc: RoomDoc | null
  /** Message from the last failed poll, cleared by the next success. */
  error: string | null
  /** Browser clock at the last successful poll. Drives the map's timestamp. */
  updatedAt: Date | null
}

/**
 * Poll /api/room and hand the result to the tree.
 *
 * HTTP gives a server no way to push, so every update starts with the browser asking.
 * Twice a second is enough: the document itself only changes at about that rate, and the
 * dot's CSS transition covers the gap between polls.
 *
 * A failed poll keeps the last good document on screen rather than blanking the map,
 * which matters when a demo machine drops a packet.
 */
export function useRoomStatus(intervalMs = 500): RoomStatus {
  const [doc, setDoc] = useState<RoomDoc | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null)

  useEffect(() => {
    let cancelled = false
    const controller = new AbortController()

    async function poll() {
      try {
        const next = await fetchRoom(controller.signal)
        if (cancelled) return
        setDoc(next)
        setUpdatedAt(new Date())
        setError(null)
      } catch (err) {
        if (cancelled || controller.signal.aborted) return
        setError(err instanceof Error ? err.message : String(err))
      }
    }

    void poll()
    const id = setInterval(() => void poll(), intervalMs)

    return () => {
      cancelled = true
      controller.abort()
      clearInterval(id)
    }
  }, [intervalMs])

  return { doc, error, updatedAt }
}
