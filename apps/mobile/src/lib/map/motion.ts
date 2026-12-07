/**
 * How the globe moves by itself: momentum after a fling, the flight to a tapped pin and
 * the slow turn while nobody touches it. No React, no clock of its own: every call says
 * what time it is (milliseconds), so it can be tested by passing times.
 *
 * `step` says how far to move; the caller applies it to the view.
 */
import type { View } from './globe';

/** A fling dies away with this time constant. */
export const MOMENTUM_MS = 450;
/** Below this (pixels per millisecond) a fling has stopped. */
const STOPPED = 0.02;
const MAX_SPEED = 3;
/** Nobody touched it for this long: it starts turning again. */
export const IDLE_BEFORE_TURN_MS = 3000;
export const TURN_DEGREES_PER_SECOND = 4;
/** The turn is drawn this often: it is slow, and every drawing costs. */
export const TURN_EVERY_MS = 50;
/** A flight takes this long, plus this much for half way round the globe. */
const FLIGHT_MIN_MS = 450;
const FLIGHT_FAR_MS = 750;

export type Kind = 'held' | 'idle' | 'fling' | 'flight' | 'turn';

/** What to do to the view now. `none` when nothing moves this frame. */
export interface Step {
  kind: Kind;
  /** A finger's worth of travel, in pixels (the fling). */
  dx: number;
  dy: number;
  /** Degrees to add, and the zoom factor. */
  longitude: number;
  latitude: number;
  zoom: number;
  /** Where a flight is now (not a change: it doesn't depend on what was drawn). */
  at: View | null;
  /** The flight just ended: call it. */
  arrived: (() => void) | null;
}

const none = (kind: Kind): Step => ({
  kind,
  dx: 0,
  dy: 0,
  longitude: 0,
  latitude: 0,
  zoom: 1,
  at: null,
  arrived: null,
});

const wrapDiff = (to: number, from: number) => ((((to - from + 180) % 360) + 360) % 360) - 180;
const ease = (t: number) => (t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2);

export class Motion {
  private touching = false;
  private vx = 0;
  private vy = 0;
  private touched: number;
  private flight: {
    from: View;
    to: View;
    since: number;
    takes: number;
    arrive: () => void;
  } | null = null;
  private owed = 0;

  /** `clock` says what time it is, in milliseconds. */
  constructor(private readonly clock: () => number = () => performance.now()) {
    this.touched = clock();
  }

  /** A finger went down: everything stops, a pending arrival is forgotten. */
  grab(now = this.clock()): void {
    this.touching = true;
    this.vx = 0;
    this.vy = 0;
    this.flight = null;
    this.touched = now;
  }

  /** The finger lifted, still moving at (vx, vy) pixels per millisecond. */
  release(vx: number, vy: number, now = this.clock()): void {
    this.touching = false;
    this.touched = now;
    const speed = Math.hypot(vx, vy);
    const cap = speed > MAX_SPEED ? MAX_SPEED / speed : 1;
    this.vx = speed * cap < STOPPED ? 0 : vx * cap;
    this.vy = speed * cap < STOPPED ? 0 : vy * cap;
  }

  /** Something happened (a bubble opened or closed): the wait for the turn restarts. */
  poke(now = this.clock()): void {
    this.touched = now;
  }

  /** Turns from `from` to face `to`, then calls `arrive`. */
  flyTo(from: View, to: View, arrive: () => void, now = this.clock()): void {
    this.vx = 0;
    this.vy = 0;
    const turn = Math.hypot(wrapDiff(to.longitude, from.longitude), to.latitude - from.latitude);
    const takes = FLIGHT_MIN_MS + FLIGHT_FAR_MS * Math.min(turn / 180, 1);
    this.flight = { from, to, since: now, takes, arrive };
    this.touched = now;
  }

  get busy(): boolean {
    return this.touching || this.flight !== null || this.vx !== 0 || this.vy !== 0;
  }

  /** `dt` is the time since the last call. */
  step(dt: number, now: number, turning: boolean): Step {
    if (this.touching) return none('held');
    if (this.flight) return this.fly(now, this.flight);
    if (this.vx !== 0 || this.vy !== 0) {
      const step = { ...none('fling'), dx: this.vx * dt, dy: this.vy * dt };
      const slow = Math.exp(-dt / MOMENTUM_MS);
      this.vx *= slow;
      this.vy *= slow;
      if (Math.hypot(this.vx, this.vy) < STOPPED) this.vx = this.vy = 0;
      return step;
    }
    if (!turning || now - this.touched < IDLE_BEFORE_TURN_MS) {
      this.owed = 0;
      return none('idle');
    }
    this.owed += dt;
    if (this.owed < TURN_EVERY_MS) return none('turn');
    const step = { ...none('turn'), longitude: (-TURN_DEGREES_PER_SECOND * this.owed) / 1000 };
    this.owed = 0;
    return step;
  }

  private fly(now: number, flight: NonNullable<Motion['flight']>): Step {
    const { from, to } = flight;
    const done = Math.min((now - flight.since) / flight.takes, 1);
    if (done >= 1) {
      this.flight = null;
      this.touched = now;
      return { ...none('flight'), at: to, arrived: flight.arrive };
    }
    const share = ease(done);
    return {
      ...none('flight'),
      at: {
        longitude: from.longitude + wrapDiff(to.longitude, from.longitude) * share,
        latitude: from.latitude + (to.latitude - from.latitude) * share,
        zoom: from.zoom * (to.zoom / from.zoom) ** share,
      },
    };
  }
}
