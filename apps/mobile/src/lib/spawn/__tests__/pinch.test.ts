import {
  MAX_SCALE,
  MIN_SCALE,
  clampPan,
  distance,
  isDownwardDrag,
  isZoomed,
  maxPan,
  pinchScale,
  shouldDismiss,
} from '@/lib/spawn/pinch';

describe('pinch maths', () => {
  it('measures the gap between two fingers', () => {
    expect(distance({ x: 0, y: 0 }, { x: 3, y: 4 })).toBe(5);
  });

  it('scales with the fingers, from where the pinch started', () => {
    expect(pinchScale(1, 100, 200)).toBe(2);
    expect(pinchScale(2, 100, 150)).toBe(3);
    expect(pinchScale(2, 100, 25)).toBe(MIN_SCALE);
  });

  it('never goes past the limits, and survives a zero start or a bad number', () => {
    expect(pinchScale(1, 10, 1000)).toBe(MAX_SCALE);
    expect(pinchScale(2, 0, 100)).toBe(2);
    expect(pinchScale(2, 100, Number.NaN)).toBe(2);
    expect(pinchScale(9, 0, 0)).toBe(MAX_SCALE);
  });

  it('keeps the picture’s edges inside the frame', () => {
    expect(maxPan(300, 1)).toBe(0);
    expect(maxPan(300, 2)).toBe(150);
    expect(clampPan(400, 300, 2)).toBe(150);
    expect(clampPan(-400, 300, 2)).toBe(-150);
    expect(clampPan(40, 300, 1)).toBe(0);
  });

  it('calls a picture zoomed only once it is clearly bigger', () => {
    expect(isZoomed(1)).toBe(false);
    expect(isZoomed(1.05)).toBe(false);
    expect(isZoomed(1.5)).toBe(true);
  });

  it('starts a swipe-down only for a finger going mostly down', () => {
    expect(isDownwardDrag(2, 30)).toBe(true);
    expect(isDownwardDrag(0, 5)).toBe(false);
    expect(isDownwardDrag(40, 30)).toBe(false);
    expect(isDownwardDrag(0, -40)).toBe(false);
  });

  it('closes on a long swipe down, or a short fast one, not on a small slow one', () => {
    expect(shouldDismiss(150, 0.1)).toBe(true);
    expect(shouldDismiss(60, 1.2)).toBe(true);
    expect(shouldDismiss(60, 0.2)).toBe(false);
    expect(shouldDismiss(5, 3)).toBe(false);
  });
});
