import type { PlanName, SparksPackKey } from '@/api/types';

/**
 * Plans and Sparks packs, simulated: nothing is charged. "Buy" asks the API to start the plan
 * or add the pack (contract 0.18.0), and that is all it does. Prices (monthly) and contents are
 * the owner's; what a plan allows and what a pack holds are the API's (`queries/plans.py`),
 * which this must agree with.
 */
export interface Plan {
  key: PlanName;
  name: string;
  /** One line under the name. */
  tagline: string;
  /** In euro cents, so that no price is ever a float. */
  cents: number;
  includes: string[];
}

export interface SparksPack {
  key: SparksPackKey;
  sparks: number;
  cents: number;
}

export const PLANS: readonly Plan[] = [
  {
    key: 'alive',
    name: 'Alive',
    tagline: 'Enough to introduce your genial to the world.',
    cents: 399,
    includes: ['2 photos a week'],
  },
  {
    key: 'active',
    name: 'Active',
    tagline: 'Out and about most days.',
    cents: 999,
    includes: ['4 photos and 1 video a week'],
  },
  {
    key: 'star',
    name: 'Star',
    tagline: 'Every day, people check what yours is up to.',
    cents: 2499,
    includes: ['A photo every day', '3 videos a week'],
  },
  {
    key: 'superstar',
    name: 'Superstar',
    tagline: 'Never off camera.',
    cents: 4999,
    includes: ['A photo and a video every day'],
  },
];

export const PACKS: readonly SparksPack[] = [
  { key: 'sparks-10', sparks: 10, cents: 99 },
  { key: 'sparks-35', sparks: 35, cents: 299 },
  { key: 'sparks-65', sparks: 65, cents: 499 },
];

export const SPARKS_LINE = 'Sparks let you nudge your genial or order an extra post.';

/** What things cost in Sparks. */
export const SPARK_COSTS = [
  { what: 'Nudge', sparks: 5 },
  { what: 'Photo', sparks: 5 },
  { what: 'Video', sparks: 40 },
] as const;

/** The one-off ticket to spawn a genial. */
export const SPAWN_TICKET = {
  cents: 499,
  includes: ['3 looks to choose from', 'A 15 s intro video', '4 weeks of 1 photo a week'],
} as const;

export const DEMO_NOTE = 'Demo: no payment';

/** What the alpha says instead of Buy: the team grants plans and Sparks (`purchases_enabled`). */
export const GRANTED_NOTE = 'Plans are granted by the team during the alpha.';

/** "€3.99". */
export function euro(cents: number): string {
  return `€${(cents / 100).toFixed(2)}`;
}
