/**
 * The popularity tiers, worked out on the phone from the score (0 to 100, ADR 0073): Rising from
 * 0, Hot from 30, Star from 50, Icon from 70. For people only, like the score.
 */

export type TierKey = 'rising' | 'hot' | 'star' | 'icon';

export interface Tier {
  key: TierKey;
  name: string;
  /** The lowest score in the tier. */
  min: number;
}

export const TIERS: readonly Tier[] = [
  { key: 'rising', name: 'Rising', min: 0 },
  { key: 'hot', name: 'Hot', min: 30 },
  { key: 'star', name: 'Star', min: 50 },
  { key: 'icon', name: 'Icon', min: 70 },
];

/** From this score a genial is an Icon: its badge, its gold edge, the Icons row. */
export const ICON_MIN = 70;

export function tierOf(score: number): Tier {
  let found = TIERS[0]!;
  for (const tier of TIERS) if (score >= tier.min) found = tier;
  return found;
}

export const isIcon = (score: number | null | undefined): boolean =>
  typeof score === 'number' && score >= ICON_MIN;

/** The next tier up and the points still missing; `null` for an Icon (the top). */
export function nextTier(score: number): { tier: Tier; points: number } | null {
  const tier = TIERS.find((t) => t.min > score);
  return tier ? { tier, points: tier.min - score } : null;
}

/** "3 points to Star", "1 point to Hot"; `null` at the top. */
export function toNextText(score: number): string | null {
  const next = nextTier(score);
  if (!next) return null;
  return `${next.points} ${next.points === 1 ? 'point' : 'points'} to ${next.tier.name}`;
}
