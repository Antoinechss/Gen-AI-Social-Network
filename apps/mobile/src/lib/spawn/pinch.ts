/** The maths of pinching a picture: kept apart from the gesture so it can be tested. */

export const MIN_SCALE = 1;
export const MAX_SCALE = 4;
/** How far a double tap zooms in. */
export const DOUBLE_TAP_SCALE = 2.5;
/** Below this a released pinch snaps back to the whole picture. */
export const SNAP_SCALE = 1.08;

export type Point = { x: number; y: number };

export function distance(a: Point, b: Point): number {
  'worklet';
  return Math.hypot(a.x - b.x, a.y - b.y);
}

export function clamp(value: number, low: number, high: number): number {
  'worklet';
  return Math.min(high, Math.max(low, value));
}

/** The scale after a pinch that started at `base` with fingers `start` apart, now `now` apart. */
export function pinchScale(base: number, start: number, now: number): number {
  'worklet';
  if (!(start > 0) || !Number.isFinite(now)) return clamp(base, MIN_SCALE, MAX_SCALE);
  return clamp((base * now) / start, MIN_SCALE, MAX_SCALE);
}

/**
 * How far a picture of `size` may be moved at `scale`: its edges never leave the frame's
 * edges. At scale 1 it cannot move at all.
 */
export function maxPan(size: number, scale: number): number {
  'worklet';
  return Math.max(0, (size * (scale - 1)) / 2);
}

export function clampPan(value: number, size: number, scale: number): number {
  'worklet';
  const limit = maxPan(size, scale);
  return clamp(value, -limit, limit);
}

export function isZoomed(scale: number): boolean {
  'worklet';
  return scale > SNAP_SCALE;
}

/** A swipe down this far (points), or this fast (points per ms), closes the viewer. */
export const DISMISS_DISTANCE = 120;
export const DISMISS_SPEED = 0.8;

/** One finger going mostly down: the start of a swipe-down, not of a swipe sideways. */
export function isDownwardDrag(dx: number, dy: number): boolean {
  'worklet';
  return dy > 10 && dy > Math.abs(dx) * 1.5;
}

export function shouldDismiss(dy: number, vy: number): boolean {
  'worklet';
  return dy > DISMISS_DISTANCE || (dy > 20 && vy > DISMISS_SPEED);
}

/** How much of the viewer is left (1 whole, 0 gone) when the picture has been pulled `pull` down. */
export function dimFor(pull: number, height: number): number {
  'worklet';
  if (!(height > 0)) return 1;
  return 1 - Math.min(1, Math.max(0, pull) / (height * 0.35));
}
