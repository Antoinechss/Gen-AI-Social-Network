import { ICON_PATHS, ICON_SOLIDS } from '../icons/Icon';

/** The number of closed subpaths: a lens is a circle plus the glint cut out of it. */
const subpaths = (d: string) => (d.match(/Z/g) ?? []).length;

describe('the genial and Sparks icons', () => {
  it('draw the genial as lines with two solid lenses, each with a glint cut out', () => {
    expect(ICON_PATHS.genial.length).toBeGreaterThan(0);
    const lenses = ICON_SOLIDS.genial ?? [];
    expect(lenses).toHaveLength(2);
    // Filled with the even-odd rule: the second subpath is a hole.
    for (const lens of lenses) expect(subpaths(lens)).toBe(2);
  });

  it('draw Sparks as one solid lens with a glint cut out, and no line', () => {
    expect(ICON_PATHS.spark).toHaveLength(0);
    const lens = ICON_SOLIDS.spark ?? [];
    expect(lens).toHaveLength(1);
    expect(subpaths(lens[0] ?? '')).toBe(2);
  });

  it('keep sparkles for the look placeholder', () => {
    expect(ICON_PATHS.sparkles.length).toBeGreaterThan(0);
    expect(ICON_SOLIDS.sparkles).toBeUndefined();
  });
});
