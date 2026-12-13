import * as SecureStore from 'expo-secure-store';

/** The push token this phone registered, and for whom: to remove it again on sign-out. */
const KEY = 'push.token.v1';

export interface StoredPushToken {
  userId: string;
  token: string;
}

export async function saveToken(value: StoredPushToken): Promise<void> {
  await SecureStore.setItemAsync(KEY, JSON.stringify(value));
}

export async function loadToken(): Promise<StoredPushToken | null> {
  try {
    const raw: unknown = JSON.parse((await SecureStore.getItemAsync(KEY)) ?? 'null');
    if (typeof raw !== 'object' || raw === null) return null;
    const { userId, token } = raw as Record<string, unknown>;
    return typeof userId === 'string' && typeof token === 'string' ? { userId, token } : null;
  } catch {
    return null;
  }
}

export async function clearToken(): Promise<void> {
  await SecureStore.deleteItemAsync(KEY);
}
