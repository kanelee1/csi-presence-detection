/*
 * Metres to SVG user units.
 *
 * The Y flip lives here and nowhere else. Room Y runs up from the floor; SVG Y runs down
 * from the top of the viewport. Every SVG child in the map calls these functions instead
 * of doing the arithmetic inline, so there is one place to check the flip and one place
 * to change the padding.
 */

import type { RoomConfig } from '../config/room'

/**
 * SVG units per metre.
 *
 * This also sets how large map text looks. The <svg> is capped at its natural width, so
 * a font-size of 12 in the stylesheet renders at about 12 real pixels. Lowering this
 * number makes every label look bigger relative to the room.
 */
const PX_PER_M = 200

/** Space around the plot for axis labels. */
const PAD = { left: 76, right: 44, top: 40, bottom: 56 }

export interface Projection {
  /** Metres along X to an SVG x coordinate. */
  toSvgX: (metres: number) => number
  /** Metres along Y to an SVG y coordinate. Inverts the axis. */
  toSvgY: (metres: number) => number
  /** A distance in metres to a length in SVG units. No origin, no flip. */
  toSvgLength: (metres: number) => number
  viewBox: string
  /** Natural size in SVG units. RoomMap caps the element here so text stays 1:1. */
  width: number
  height: number
  /** The plot rectangle in SVG units, for drawing the walls. */
  plot: { x: number; y: number; w: number; h: number }
}

export function createProjection(room: RoomConfig): Projection {
  const w = room.widthM * PX_PER_M
  const h = room.heightM * PX_PER_M
  const floor = PAD.top + h
  const width = PAD.left + w + PAD.right
  const height = PAD.top + h + PAD.bottom

  return {
    toSvgX: (metres) => PAD.left + metres * PX_PER_M,
    toSvgY: (metres) => floor - metres * PX_PER_M,
    toSvgLength: (metres) => metres * PX_PER_M,
    viewBox: `0 0 ${width} ${height}`,
    width,
    height,
    plot: { x: PAD.left, y: PAD.top, w, h },
  }
}

/** Whole-metre gridline positions strictly inside the room, e.g. [1, 2, 3]. */
export function gridLines(extentM: number): number[] {
  const lines: number[] = []
  for (let m = 1; m < extentM; m += 1) lines.push(m)
  return lines
}
