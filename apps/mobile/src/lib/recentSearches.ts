import * as SecureStore from 'expo-secure-store';

/** A genial found through Explore's search, as much of it as a row of recent searches shows. */
export interface RecentGenial {
  handle: string;
  name: string;
  avatar: string | null;
}

export const MAX_RECENT = 10;
// SecureStore: some iOS versions reject a value over about 2 KB.
const MAX_CHARS = 1800;

/** One list per account (`owner` is the user's id, or `anonymous`), so none shows in another. */
const keyFor = (owner: string) => `recent.search.${owner}`;

export async function loadRecent(owner: string): Promise<RecentGenial[]> {
  try {
    const raw = await SecureStore.getItemAsync(keyFor(owner));
    if (!raw) return [];
    const list = JSON.parse(raw) as RecentGenial[];
    return list
      .filter((g) => typeof g?.handle === 'string' && typeof g?.name === 'string')
      .slice(0, MAX_RECENT);
  } catch {
    return [];
  }
}

async function save(owner: string, list: RecentGenial[]): Promise<RecentGenial[]> {
  const kept = list.slice(0, MAX_RECENT);
  while (kept.length > 1 && JSON.stringify(kept).length > MAX_CHARS) kept.pop();
  try {
    if (kept.length === 0) await SecureStore.deleteItemAsync(keyFor(owner));
    else await SecureStore.setItemAsync(keyFor(owner), JSON.stringify(kept));
  } catch {
    // A list that can't be kept is just a shorter memory.
  }
  return kept;
}

/** Puts a genial first, once: the last ten, newest first. */
export async function rememberGenial(owner: string, genial: RecentGenial) {
  const others = (await loadRecent(owner)).filter((g) => g.handle !== genial.handle);
  return save(owner, [genial, ...others]);
}

export async function forgetGenial(owner: string, handle: string) {
  return save(
    owner,
    (await loadRecent(owner)).filter((g) => g.handle !== handle),
  );
}

/** Empties one account's list: its "Clear all", and when it signs out. */
export async function clearRecent(owner: string): Promise<void> {
  try {
    await SecureStore.deleteItemAsync(keyFor(owner));
  } catch {
    // Nothing to clear.
  }
}
