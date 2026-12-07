import { START, type View } from '../map/globe';
import {
  IDLE_BEFORE_TURN_MS,
  Motion,
  MOMENTUM_MS,
  TURN_DEGREES_PER_SECOND,
  TURN_EVERY_MS,
} from '../map/motion';

const motion = (now = 0) => new Motion(() => now);
const FRAME = 16;

describe('a fling', () => {
  it('keeps the globe turning after the finger lifts, and dies away', () => {
    const m = motion();
    m.grab(0);
    expect(m.step(FRAME, 16, true).kind).toBe('held');
    m.release(1, -0.5, 100);

    const first = m.step(FRAME, 116, true);
    expect(first.kind).toBe('fling');
    expect(first.dx).toBeCloseTo(FRAME);
    expect(first.dy).toBeCloseTo(-FRAME / 2);

    let travelled = first.dx;
    let at = 116;
    let steps = 0;
    while (m.busy && steps < 1000) {
      const step = m.step(FRAME, (at += FRAME), true);
      expect(step.dx).toBeLessThan(first.dx); // slower every frame
      travelled += step.dx;
      steps += 1;
    }
    expect(m.busy).toBe(false);
    // About velocity x time constant: the distance of an exponential decay.
    expect(travelled).toBeGreaterThan(MOMENTUM_MS * 0.7);
    expect(travelled).toBeLessThan(MOMENTUM_MS * 1.3);
  });

  it('is capped, and a slow release is no fling', () => {
    const fast = motion();
    fast.release(30, 0, 0);
    expect(fast.step(FRAME, 16, true).dx).toBeCloseTo(3 * FRAME);
    const slow = motion();
    slow.release(0.01, 0, 0);
    expect(slow.busy).toBe(false);
  });

  it('is stopped by a touch', () => {
    const m = motion();
    m.release(1, 0, 0);
    m.grab(10);
    expect(m.step(FRAME, 26, true).kind).toBe('held');
    m.release(0, 0, 30);
    expect(m.busy).toBe(false);
  });
});

describe('the turn by itself', () => {
  it('waits a few seconds after the last touch, then turns slowly, drawn every so often', () => {
    const m = motion();
    m.release(0, 0, 1000);
    expect(m.step(FRAME, 1000 + IDLE_BEFORE_TURN_MS - 1, true).kind).toBe('idle');

    let now = 1000 + IDLE_BEFORE_TURN_MS;
    let degrees = 0;
    let draws = 0;
    for (let i = 0; i < 100; i++) {
      const step = m.step(FRAME, (now += FRAME), true);
      expect(step.kind).toBe('turn');
      if (step.longitude !== 0) {
        draws += 1;
        degrees += step.longitude;
      }
    }
    const seconds = (100 * FRAME) / 1000;
    expect(degrees).toBeLessThan(0); // the surface moves east
    expect(Math.abs(degrees)).toBeCloseTo(TURN_DEGREES_PER_SECOND * seconds, 0);
    expect(draws).toBeLessThanOrEqual(Math.ceil((100 * FRAME) / TURN_EVERY_MS));
    expect(draws).toBeGreaterThan(0);
  });

  it('never starts when it should not (reduced motion, a bubble open)', () => {
    const m = motion();
    expect(m.step(FRAME, 60_000, false).kind).toBe('idle');
  });

  it('starts its wait again after a poke', () => {
    const m = motion();
    m.poke(10_000);
    expect(m.step(FRAME, 10_000 + IDLE_BEFORE_TURN_MS - 1, true).kind).toBe('idle');
    expect(m.step(FRAME, 10_000 + IDLE_BEFORE_TURN_MS + 1, true).kind).toBe('turn');
  });
});

describe('a flight', () => {
  const from: View = START;
  const to: View = { longitude: -150, latitude: 10, zoom: 2 };

  it('goes the short way round, eases, ends exactly on target and then calls back', () => {
    const arrive = jest.fn();
    const m = motion();
    m.flyTo(from, to, arrive, 0);
    const mid = m.step(FRAME, 500, true).at;
    expect(mid).not.toBeNull();
    // 10 -> -150 is 160 degrees west, or 200 east: it goes west.
    let last = from.longitude;
    for (let t = 100; t < 1200; t += 100) {
      const at = m.step(FRAME, t, true).at;
      if (!at) break;
      expect(at.longitude).toBeLessThanOrEqual(last + 0.001);
      last = at.longitude;
    }
    const end = m.step(FRAME, 5000, true);
    expect(end.at).toEqual(to);
    expect(end.arrived).toBe(arrive);
    expect(m.busy).toBe(false);
  });

  it('wraps over the date line rather than back across the world', () => {
    const m = motion();
    m.flyTo({ ...from, longitude: 170 }, { ...from, longitude: -170 }, jest.fn(), 0);
    const at = m.step(FRAME, 300, true).at;
    expect(at?.longitude).toBeGreaterThan(170); // 170 -> 190, not 170 -> -170
  });

  it('is forgotten when a finger lands', () => {
    const arrive = jest.fn();
    const m = motion();
    m.flyTo(from, to, arrive, 0);
    m.grab(100);
    expect(m.step(FRAME, 5000, true).arrived).toBeNull();
    expect(arrive).not.toHaveBeenCalled();
  });

  it('is longer for a longer way', () => {
    const near = motion();
    near.flyTo(from, { ...from, longitude: 12 }, jest.fn(), 0);
    const far = motion();
    far.flyTo(from, { ...from, longitude: -150 }, jest.fn(), 0);
    expect(near.step(FRAME, 500, true).arrived).not.toBeNull();
    expect(far.step(FRAME, 500, true).arrived).toBeNull();
  });
});
