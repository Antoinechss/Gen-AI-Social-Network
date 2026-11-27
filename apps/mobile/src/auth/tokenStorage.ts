import * as SecureStore from 'expo-secure-store';

import type { PublicUser } from '@/api/types';

export type StoredSession =
  | { kind: 'anonymous'; accessToken: string; refreshToken: string }
  | { kind: 'user'; accessToken: string; refreshToken: string; user: PublicUser };

// Stored as separate entries: some iOS versions reject values over ~2 KB.
const KEYS = {
  access: 'auth.access_token',
  refresh: 'auth.refresh_token',
  meta: 'auth.session',
} as const;

type Meta = { kind: 'anonymous' } | { kind: 'user'; user: PublicUser };

export async function loadSession(): Promise<StoredSession | null> {
  const [accessToken, refreshToken, rawMeta] = await Promise.all([
    SecureStore.getItemAsync(KEYS.access),
    SecureStore.getItemAsync(KEYS.refresh),
    SecureStore.getItemAsync(KEYS.meta),
  ]);
  if (!accessToken || !refreshToken || !rawMeta) return null;
  try {
    const meta = JSON.parse(rawMeta) as Meta;
    if (meta.kind === 'user') return { kind: 'user', accessToken, refreshToken, user: meta.user };
    if (meta.kind === 'anonymous') return { kind: 'anonymous', accessToken, refreshToken };
  } catch {
    // Corrupt entry: treat as no session.
  }
  return null;
}

export async function saveSession(session: StoredSession): Promise<void> {
  const meta: Meta =
    session.kind === 'user' ? { kind: 'user', user: session.user } : { kind: 'anonymous' };
  await Promise.all([
    SecureStore.setItemAsync(KEYS.access, session.accessToken),
    SecureStore.setItemAsync(KEYS.refresh, session.refreshToken),
    SecureStore.setItemAsync(KEYS.meta, JSON.stringify(meta)),
  ]);
}

export async function clearSession(): Promise<void> {
  await Promise.all(Object.values(KEYS).map((key) => SecureStore.deleteItemAsync(key)));
}
