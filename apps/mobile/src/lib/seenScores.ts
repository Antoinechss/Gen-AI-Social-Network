import * as SecureStore from 'expo-secure-store';

/**
 * The score each genial had when this phone last showed it, so the feed's chip can say "+2"
 * when it went up since. Kept on the phone only, for the most recent genials.
 */

const KEY = 'popularity.seen';
export const MAX_SEEN = 40;
// SecureStore: some iOS versions reject a value over about 2 KB.
const MAX_CHARS = 1800;

/** Handle to score, the most recently seen last. */
let seen: Map<string, number> | null = null;
let loading: Promise<Map<string, number>> | null = null;

async function load(): Promise<Map<string, number>> {
  if (seen) return seen;
  loading ??= (async () => {
    const map = new Map<string, number>();
    try {
      const raw = await SecureStore.getItemAsync(KEY);
      const list = raw ? (JSON.parse(raw) as [string, number][]) : [];
      for (const [handle, score] of list) {
        if (typeof handle === 'string' && typeof score === 'number') map.set(handle, score);
      }
    } catch {
      // Nothing remembered: no "+" this time.
    }
    seen = map;
    return map;
  })();
  return loading;
}

function save(map: Map<string, number>) {
  let list = [...map.entries()].slice(-MAX_SEEN);
  while (list.length > 1 && JSON.stringify(list).length > MAX_CHARS) list = list.slice(1);
  SecureStore.setItemAsync(KEY, JSON.stringify(list)).catch(() => {
    // A memory that can't be kept just means no "+" next time.
  });
}

/**
 * Notes that `handle` was just shown at `score`, and says how many points it gained since this
 * phone last showed it: 0 the first time, and when it stayed or fell.
 */
export async function noteSeen(handle: string, score: number): Promise<number> {
  const map = await load();
  const before = map.get(handle);
  map.delete(handle);
  map.set(handle, score);
  while (map.size > MAX_SEEN) map.delete(map.keys().next().value!);
  if (before !== score) save(map);
  return before === undefined ? 0 : Math.max(0, score - before);
}

/** For tests: forget what was loaded. */
export function resetSeen() {
  seen = null;
  loading = null;
}
