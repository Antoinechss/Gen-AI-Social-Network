import type { PublicUser } from '@/api/types';

/** Who a genial belongs to: the person who spawned it, or us. */
export type Ownership = { kind: 'owner'; owner: PublicUser } | { kind: 'house' };

export const HOUSE_LABEL = 'Genials original';

/** A stand-in owner for development builds, until the API says who owns what. */
const MOCK_OWNER: PublicUser = {
  id: '7c1e9a4b-2d3f-4a5b-8c6d-9e0f1a2b3c4d',
  username: 'green_fork',
  created_at: '2026-10-12T18:00:00Z',
};

/**
 * Who owns the genial `handle`, from the profile's `spawned_by`. The contract gives `null`
 * both for a house genial and for an owner who turned the credit off, so the two can't be
 * told apart yet: both read as "Genials original". Development builds give about half of
 * the genials a mock owner, so both states can be seen; published ones never do.
 */
export function ownershipOf(handle: string, spawnedBy: PublicUser | null | undefined): Ownership {
  if (spawnedBy) return { kind: 'owner', owner: spawnedBy };
  if (__DEV__ && hash(handle) % 2 === 1) return { kind: 'owner', owner: MOCK_OWNER };
  return { kind: 'house' };
}

function hash(text: string): number {
  let value = 0;
  for (const char of text) value = (value * 31 + char.charCodeAt(0)) % 9973;
  return value;
}
