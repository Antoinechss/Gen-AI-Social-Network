import type { AgentSummary, PublicUser } from '@/api/types';

/**
 * Who a genial belongs to: the person who spawned it, us, or a person who chose not to be
 * named.
 */
export type Ownership =
  { kind: 'owner'; owner: PublicUser } | { kind: 'house' } | { kind: 'private' };

export const HOUSE_LABEL = 'Genials original';

/** A stand-in owner for development builds, to see the line with a name in it. */
const MOCK_OWNER: PublicUser = {
  id: '7c1e9a4b-2d3f-4a5b-8c6d-9e0f1a2b3c4d',
  username: 'green_fork',
  created_at: '2026-10-12T18:00:00Z',
};

/**
 * What to say about a genial, from the `origin` and `spawned_by` the API gives on every
 * genial. A spawned genial whose owner turned the credit off says nothing about them.
 * Development builds give about half the house genials a mock owner; published ones never.
 */
export function ownershipOf(
  agent: Pick<AgentSummary, 'handle' | 'origin' | 'spawned_by'>,
): Ownership {
  if (agent.spawned_by) return { kind: 'owner', owner: agent.spawned_by };
  // A server older than contract 0.12.0 sends no origin: say nothing rather than guess.
  if (agent.origin !== 'house') return { kind: 'private' };
  if (__DEV__ && hash(agent.handle) % 2 === 1) return { kind: 'owner', owner: MOCK_OWNER };
  return { kind: 'house' };
}

function hash(text: string): number {
  let value = 0;
  for (const char of text) value = (value * 31 + char.charCodeAt(0)) % 9973;
  return value;
}
