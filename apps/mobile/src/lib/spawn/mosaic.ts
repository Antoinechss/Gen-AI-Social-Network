/** The waiting screen's mosaic: where the blocks are, and which one changes next. */

/** The blocks on a grid of 4 by 6, mixed sizes: column, row, width, height. */
export const GRID = { columns: 4, rows: 6 } as const;
export const TILES = [
  [0, 0, 2, 2],
  [2, 0, 2, 1],
  [2, 1, 1, 2],
  [3, 1, 1, 1],
  [3, 2, 1, 1],
  [0, 2, 2, 1],
  [0, 3, 1, 2],
  [1, 3, 2, 2],
  [3, 3, 1, 1],
  [3, 4, 1, 2],
  [0, 5, 2, 1],
  [2, 5, 1, 1],
] as const;

/** One block changes every 2 to 3 seconds; more slowly under Reduce Motion. */
export function swapDelay(reduceMotion: boolean, random = Math.random): number {
  return (reduceMotion ? 5000 : 2000) + Math.floor(random() * 1000);
}

const pick = <T>(from: readonly T[], random: () => number): T =>
  from[Math.floor(random() * from.length)]!;

/**
 * Which picture (an index into `count`) each block starts with: all of them once, in a mixed
 * order, before any is shown twice. Empty when there are no pictures.
 */
export function firstPictures(count: number, random = Math.random): number[] {
  if (count === 0) return [];
  const order = Array.from({ length: count }, (_, i) => i);
  for (let i = order.length - 1; i > 0; i -= 1) {
    const j = Math.floor(random() * (i + 1));
    [order[i], order[j]] = [order[j]!, order[i]!];
  }
  return TILES.map((_, i) => order[i % count]!);
}

/**
 * The next change: a block other than the last one, and a picture that isn't on screen if
 * there is one, else any but the block's own. Null when there is nothing to change to.
 */
export function nextSwap(
  shown: readonly number[],
  count: number,
  last: number | null,
  random = Math.random,
): { tile: number; picture: number } | null {
  if (count < 2 || shown.length === 0) return null;
  const tiles = shown.map((_, i) => i).filter((i) => i !== last);
  const tile = pick(tiles, random);
  const all = Array.from({ length: count }, (_, i) => i);
  const unseen = all.filter((picture) => !shown.includes(picture));
  const others = all.filter((picture) => picture !== shown[tile]);
  return { tile, picture: pick(unseen.length > 0 ? unseen : others, random) };
}
