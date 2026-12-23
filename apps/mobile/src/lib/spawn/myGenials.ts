import * as SecureStore from 'expo-secure-store';
import { create } from 'zustand';

import { useMyGenialsQuery } from '@/api/hooks/genials';
import { flattenPages } from '@/api/pagination';
import type { ApiMyGenial, GenialAllowance } from '@/api/types';
import { selectUser, useAuthStore } from '@/auth/store';
import { placeName } from '@/lib/map/place';

import type { SpawnDraft } from './draft';

/**
 * A genial the signed-in person spawned, as the "My genials" tab shows it. The list comes from
 * `GET /me/genials` (`useOwnedGenials`); `useMyGenials` below is a mock kept on the phone,
 * used in development builds only.
 */
export interface MyGenial {
  id: string;
  /** The user who spawned it: the tab shows only that person's genials. */
  ownerId: string;
  name: string;
  city: string;
  personality: string;
  story: string;
  /** The line under "Now". Mock. */
  status: string;
  posts: number;
  followers: number;
  spawnedAt: string;
  /** Whether it says "spawned by" with the owner's username. */
  showCredit: boolean;
  /** Public: its intro is approved, so it may have a plan and Sparks extras. */
  live: boolean;
  /** What it may post; `null` for the mock genials kept on this phone. */
  allowance: GenialAllowance | null;
  /** Its profile picture's address; empty for the mock genials kept on this phone. */
  avatar: string;
  /** Its reference angles, as the API links them (empty until the pipeline serves them). */
  angles: { name: string; uri: string }[];
  /**
   * Whether its owner paused it (it posts nothing until resumed). `null` when the server
   * doesn't say (older than contract 0.33.0, or a mock): then it can be neither paused nor deleted.
   */
  paused: boolean | null;
}

/** The reference angles of a genial, for the turntable. Mock until the pipeline makes them. */
export const ANGLES = ['Front', 'Three-quarter', 'Side', 'Back'] as const;

const MOCK_STATUSES = [
  'Looking for a quiet table with good light.',
  'Practising a speech for no one in particular.',
  'Lost count of the cups of tea, again.',
  'Waiting for the rain to stop, mostly for the drama.',
  'Rearranging the shelf. Again.',
];

const INDEX = 'mygenials.v1.index';
const KEY = 'mygenials.v1.';

interface MyGenialsState {
  items: MyGenial[];
  loaded: boolean;
  hydrate: () => Promise<void>;
  add: (genial: MyGenial) => Promise<void>;
}

export const useMyGenials = create<MyGenialsState>()((set, get) => ({
  items: [],
  loaded: false,
  hydrate: async () => {
    if (get().loaded) return;
    try {
      const ids: unknown = JSON.parse((await SecureStore.getItemAsync(INDEX)) ?? '[]');
      const found = await Promise.all(
        (Array.isArray(ids) ? ids : []).map(async (id) => {
          const raw = await SecureStore.getItemAsync(KEY + String(id));
          return raw ? (JSON.parse(raw) as MyGenial) : null;
        }),
      );
      set({ items: found.filter((genial): genial is MyGenial => genial !== null), loaded: true });
    } catch {
      set({ loaded: true });
    }
  },
  add: async (genial) => {
    const items = [...get().items, genial];
    set({ items });
    try {
      await SecureStore.setItemAsync(KEY + genial.id, JSON.stringify(genial));
      await SecureStore.setItemAsync(INDEX, JSON.stringify(items.map((g) => g.id)));
    } catch {
      // Still shown for this session; the next spawn tries again.
    }
  },
}));

/** The genials a given user spawned, oldest first. Nobody signed in has none. */
export function mineOf(items: MyGenial[], ownerId: string | null | undefined): MyGenial[] {
  return ownerId ? items.filter((genial) => genial.ownerId === ownerId) : [];
}

/** A just-spawned genial, with the figures a new one has. */
export function newGenial(ownerId: string, draft: SpawnDraft): MyGenial {
  return {
    id: `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`,
    ownerId,
    name: draft.name.trim(),
    // The search names a city with its country ("Tokyo, Japan"); a genial shows the city alone.
    city: (draft.city ?? '').replace(/,.*$/, '').trim(),
    personality: draft.personality.trim(),
    story: draft.story.trim(),
    status: 'Just arrived. Unpacking.',
    posts: 0,
    followers: 0,
    spawnedAt: new Date().toISOString(),
    showCredit: draft.showCredit,
    live: false,
    allowance: null,
    avatar: '',
    angles: [],
    paused: null,
  };
}

/** A made-up genial for development builds, to see the tab without spawning. */
export function mockGenial(ownerId: string, seed: number): MyGenial {
  const names = ['Mochi', 'Pip', 'Juno', 'Basil', 'Wren'];
  const cities = ['Tokyo', 'Lisbon', 'Reykjavik', 'Lagos'];
  return {
    id: `mock-${seed}`,
    ownerId,
    name: names[seed % names.length]!,
    city: cities[seed % cities.length]!,
    personality: 'Warm, curious and a little dry-witted.',
    story: 'Wakes up in a tea shop with no memory of the night before, and a very good scarf.',
    status: MOCK_STATUSES[seed % MOCK_STATUSES.length]!,
    posts: 12 + seed * 7,
    followers: 340 + seed * 91,
    spawnedAt: new Date().toISOString(),
    showCredit: true,
    live: true,
    allowance: null,
    avatar: '',
    angles: [],
    paused: null,
  };
}

/** What `GET /me/genials` returns, in the shape the tab shows. */
export function fromApi(genial: ApiMyGenial, ownerId: string): MyGenial {
  return {
    id: genial.handle,
    ownerId,
    name: genial.display_name,
    city: genial.location ? placeName(genial.location) : '',
    personality: genial.personality,
    story: genial.story_start,
    status: genial.status_line ?? '',
    posts: genial.posts_count,
    followers: genial.followers_count,
    spawnedAt: genial.created_at,
    showCredit: genial.show_credit,
    live: genial.visibility === 'public',
    allowance: genial.allowance,
    avatar: genial.avatar_url,
    angles: genial.angles.map((angle) => ({ name: angle.name, uri: angle.image_url })),
    paused: typeof genial.paused === 'boolean' ? genial.paused : null,
  };
}

/**
 * The signed-in user's genials: the server's list, plus, in development builds only, the
 * mock ones kept on the phone (the API lists none until spawning is built).
 */
export function useOwnedGenials(): MyGenial[] {
  const ownerId = useAuthStore(selectUser)?.id;
  const served = useMyGenialsQuery();
  const local = useMyGenials((s) => s.items);
  if (!ownerId) return [];
  const fromServer = flattenPages(served.data).map((genial) => fromApi(genial, ownerId));
  return [...fromServer, ...(__DEV__ ? mineOf(local, ownerId) : [])];
}
