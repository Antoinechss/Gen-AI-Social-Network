/**
 * Against the Prism mock (EXPO_PUBLIC_API_TARGET=prism, the default), the spawn answers with
 * the contract's examples. Prism has no memory, so the app asks for the next example by name
 * (`Prefer: example=...`) to walk through the whole flow with the mock media: creating, then
 * looks ready, then, after the pick, spawning and spawned. Against services/api nothing is
 * sent: the real server tells where the spawn stands.
 */
import { API_TARGET, type ApiTarget } from '@/lib/env';

type Stage = 'creating' | 'picked';

let stage: Stage = 'creating';
let reads = 0;

/** A new spawn, or new looks, begins: the next reads show it being made. */
export function scriptRestart(): void {
  stage = 'creating';
  reads = 0;
}

/** The pick was made: the next reads show the genial being set up. */
export function scriptPicked(): void {
  stage = 'picked';
  reads = 0;
}

/** The example the next `GET /spawn/genials/{id}` should answer with. */
export function nextExample(): string {
  reads += 1;
  if (stage === 'picked') return reads >= 2 ? 'spawned' : 'spawning';
  return reads >= 3 ? 'looksReady' : 'creating';
}

type Headers = Record<string, string>;

/** Headers for a spawn call against the mock; undefined against anything else. */
export function preferHeaders(
  call: 'read' | 'choose',
  target: ApiTarget = API_TARGET,
): Headers | undefined {
  if (target !== 'prism') return undefined;
  if (call === 'choose') return { Prefer: 'example=spawning' };
  return { Prefer: `example=${nextExample()}` };
}
