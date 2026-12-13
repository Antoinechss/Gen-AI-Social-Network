import * as SecureStore from 'expo-secure-store';

/**
 * The spawn in progress, kept on the phone so that leaving the screen (or the app) and coming
 * back carries on with it: the API has no "my current spawn" call, only a spawn by its id.
 * It belongs to the signed-in user who made it.
 */
const KEY = 'spawn.active.v1';

export async function saveActiveSpawn(userId: string, spawnId: string): Promise<void> {
  await SecureStore.setItemAsync(KEY, JSON.stringify({ userId, spawnId }));
}

/** The id of this user's spawn in progress, or null. Anything unreadable counts as none. */
export async function loadActiveSpawn(userId: string): Promise<string | null> {
  try {
    const raw: unknown = JSON.parse((await SecureStore.getItemAsync(KEY)) ?? 'null');
    if (typeof raw !== 'object' || raw === null) return null;
    const { userId: owner, spawnId } = raw as Record<string, unknown>;
    return owner === userId && typeof spawnId === 'string' ? spawnId : null;
  } catch {
    return null;
  }
}

export async function clearActiveSpawn(): Promise<void> {
  await SecureStore.deleteItemAsync(KEY);
}
