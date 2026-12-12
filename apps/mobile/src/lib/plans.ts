import * as SecureStore from 'expo-secure-store';
import { create } from 'zustand';

/**
 * Plans and Sparks packs, simulated: nothing is charged and nothing is sent. "Buy" only
 * records the choice on this phone. Prices (monthly) and contents are the owner's.
 */
export interface Plan {
  key: 'alive' | 'active' | 'star' | 'superstar';
  name: string;
  /** One line under the name. */
  tagline: string;
  /** In euro cents, so that no price is ever a float. */
  cents: number;
  includes: string[];
}

export interface SparksPack {
  key: string;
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

/** "€3.99". */
export function euro(cents: number): string {
  return `€${(cents / 100).toFixed(2)}`;
}

const KEY = 'plans.demo.v1';

interface Choice {
  plan: Plan['key'] | null;
  sparks: number;
}

interface PlansState extends Choice {
  loaded: boolean;
  hydrate: () => Promise<void>;
  buyPlan: (key: Plan['key']) => Promise<void>;
  buyPack: (pack: SparksPack) => Promise<void>;
}

async function save(choice: Choice): Promise<void> {
  try {
    await SecureStore.setItemAsync(KEY, JSON.stringify(choice));
  } catch {
    // Kept for this session; the next choice tries again.
  }
}

export const usePlans = create<PlansState>()((set, get) => ({
  plan: null,
  sparks: 0,
  loaded: false,
  hydrate: async () => {
    if (get().loaded) return;
    try {
      const saved: unknown = JSON.parse((await SecureStore.getItemAsync(KEY)) ?? 'null');
      const found = saved as Partial<Choice> | null;
      set({
        plan: PLANS.some((p) => p.key === found?.plan) ? (found?.plan ?? null) : null,
        sparks: Number.isInteger(found?.sparks) && (found?.sparks ?? 0) > 0 ? found!.sparks! : 0,
        loaded: true,
      });
    } catch {
      set({ loaded: true });
    }
  },
  buyPlan: async (key) => {
    set({ plan: key });
    await save({ plan: key, sparks: get().sparks });
  },
  buyPack: async (pack) => {
    const sparks = get().sparks + pack.sparks;
    set({ sparks });
    await save({ plan: get().plan, sparks });
  },
}));
