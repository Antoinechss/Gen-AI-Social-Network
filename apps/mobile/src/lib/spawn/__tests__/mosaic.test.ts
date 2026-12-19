import { firstPictures, GRID, nextSwap, swapDelay, TILES } from '../mosaic';

it('covers the grid exactly, with no block on another', () => {
  const cells = TILES.flatMap(([column, row, width, height]) =>
    Array.from({ length: width * height }, (_, i) => {
      return `${column + (i % width)},${row + Math.floor(i / width)}`;
    }),
  );
  expect(new Set(cells).size).toBe(cells.length);
  expect(cells).toHaveLength(GRID.columns * GRID.rows);
});

it('swaps every 2 to 3 seconds, more slowly under Reduce Motion', () => {
  expect(swapDelay(false, () => 0)).toBe(2000);
  expect(swapDelay(false, () => 0.999)).toBeLessThan(3000);
  expect(swapDelay(true, () => 0)).toBeGreaterThanOrEqual(5000);
});

it('shows every picture before repeating one, whatever their number', () => {
  expect(firstPictures(0)).toEqual([]);
  expect(new Set(firstPictures(30)).size).toBe(TILES.length);
  expect(new Set(firstPictures(5)).size).toBe(5);
  expect(firstPictures(1)).toEqual(TILES.map(() => 0));
});

it('changes another block than the last, preferring a picture not on screen', () => {
  const shown = TILES.map((_, i) => i);
  for (let n = 0; n < 50; n += 1) {
    const swap = nextSwap(shown, TILES.length + 1, 3)!;
    expect(swap.tile).not.toBe(3);
    expect(swap.picture).toBe(TILES.length);
  }
});

it('still changes the block when every picture is on screen, and does nothing with one', () => {
  const shown = TILES.map((_, i) => i % 2);
  for (let n = 0; n < 50; n += 1) {
    const swap = nextSwap(shown, 2, null)!;
    expect(swap.picture).not.toBe(shown[swap.tile]);
  }
  expect(nextSwap(firstPictures(1), 1, null)).toBeNull();
});
