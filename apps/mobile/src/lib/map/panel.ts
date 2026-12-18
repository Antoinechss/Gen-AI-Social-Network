/** The three heights of the pin panel, like Apple Maps' sheet. */
export type PanelHeight = 'small' | 'half' | 'full';

export const PANEL_HEIGHTS: readonly PanelHeight[] = ['small', 'half', 'full'];

/** Small is a header and the first genial; it never takes more than a third of the globe. */
const SMALL_MAX = 190;

export interface PanelSnaps {
  small: number;
  half: number;
  full: number;
}

/** The three heights, in points, for a globe of the given height. */
export function panelHeights(container: number): PanelSnaps {
  return {
    small: Math.min(SMALL_MAX, container * 0.32),
    half: container * 0.5,
    full: container * 0.9,
  };
}

/** How far ahead of the finger a flick carries the panel, in milliseconds of its speed. */
const CARRY_MS = 180;

/**
 * Where the panel comes to rest when let go at `height` while moving at `velocity` (points per
 * millisecond, positive downwards): the nearest of the three heights to where a flick would take
 * it. Runs on the UI thread.
 */
export function settle(height: number, velocity: number, snaps: PanelSnaps): PanelHeight {
  'worklet';
  const target = height - velocity * CARRY_MS;
  const toSmall = Math.abs(target - snaps.small);
  const toHalf = Math.abs(target - snaps.half);
  const toFull = Math.abs(target - snaps.full);
  if (toSmall <= toHalf && toSmall <= toFull) return 'small';
  return toHalf <= toFull ? 'half' : 'full';
}
