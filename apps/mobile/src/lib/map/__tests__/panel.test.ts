import { panelHeights, settle } from '@/lib/map/panel';

describe('panelHeights', () => {
  it('has a small, a half and a full height, in that order', () => {
    const { small, half, full } = panelHeights(700);
    expect(small).toBeLessThan(half);
    expect(half).toBe(350);
    expect(half).toBeLessThan(full);
    expect(full).toBeLessThan(700);
  });

  it('keeps the small height small on a tall globe, and a third of a short one', () => {
    expect(panelHeights(1200).small).toBe(190);
    expect(panelHeights(400).small).toBeCloseTo(128);
  });
});

describe('settle', () => {
  const snaps = panelHeights(700);

  it('comes to rest on the nearest height when let go still', () => {
    expect(settle(snaps.small + 20, 0, snaps)).toBe('small');
    expect(settle(snaps.half - 30, 0, snaps)).toBe('half');
    expect(settle(snaps.full - 10, 0, snaps)).toBe('full');
  });

  it('is carried on by a flick: up to the next height, down to the one below', () => {
    expect(settle(snaps.small + 20, -1.2, snaps)).not.toBe('small');
    expect(settle(snaps.full - 10, 1.5, snaps)).not.toBe('full');
    expect(settle(snaps.half + 20, 1.5, snaps)).toBe('small');
  });
});
