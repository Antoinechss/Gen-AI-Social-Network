/**
 * The popularity tiers (ADR 0073, 0081): Rising from 0, Hot from 30, Star from 50, Icon from 70.
 * The server sends each genial's tier (contract 0.34.0); these cut-offs are the fallback for an
 * older server, and say how far the next tier is (the API has no endpoint for them). For people
 * only, like the score.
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

/** The server's tier when it sends one, else the one the score falls in. */
export function tierOf(score: number, server?: TierKey | null): Tier {
  const sent = server ? TIERS.find((tier) => tier.key === server) : undefined;
  if (sent) return sent;
  let found = TIERS[0]!;
  for (const tier of TIERS) if (score >= tier.min) found = tier;
  return found;
}

export const isIcon = (score: number | null | undefined, server?: TierKey | null): boolean =>
  typeof score === 'number' && tierOf(score, server).key === 'icon';

/** The next tier up and the points still missing; `null` for an Icon (the top). */
export function nextTier(score: number): { tier: Tier; points: number } | null {
  const tier = TIERS.find((t) => t.min > score);
  return tier ? { tier, points: tier.min - score } : null;
}

/**
 * "3 points to Star", "1 point to Hot"; `null` at the top, and when the server's tier and these
 * cut-offs disagree (it moved them): then nothing rather than a wrong number.
 */
export function toNextText(score: number, server?: TierKey | null): string | null {
  const tier = tierOf(score, server);
  const following = TIERS[TIERS.indexOf(tier) + 1];
  if (!following) return null;
  const next = { tier: following, points: following.min - score };
  if (next.points <= 0 || next.points > following.min - tier.min) return null;
  return `${next.points} ${next.points === 1 ? 'point' : 'points'} to ${next.tier.name}`;
}
