/* Display formatting. Pure, no React. */

/** Six places, matching how wander and excess appear in the firmware JSON. */
export const decimal = (v: number): string => v.toFixed(6)

/** A 0..1 weight as a whole percentage. */
export const percent = (v: number): string => `${Math.round(v * 100)}%`

/** Minus sign rather than a hyphen, so negative readings line up in the column. */
export const signed = (v: number): string => (v < 0 ? `−${Math.abs(v)}` : `${v}`)

export const metres = (v: number): string => `${v.toFixed(2)} m`

export const bool = (v: boolean): string => (v ? 'true' : 'false')

/** Node ids are 64 hex characters. Nobody reads past the first few. */
export const shortId = (id: string, chars = 16): string =>
  id.length > chars ? id.slice(0, chars) : id

/** Browser wall clock. The document's `t` is an uptime counter and is never a time. */
export const clock = (d: Date): string =>
  d.toLocaleString(undefined, {
    year: 'numeric',
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
