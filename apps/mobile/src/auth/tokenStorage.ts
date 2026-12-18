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

/** The most accounts one phone keeps signed in. */
export const MAX_ACCOUNTS = 10;

/** A signed-in account kept on this phone: who it is, not its tokens. */
export interface AccountEntry {
  id: string;
  username: string;
  /**
   * Its session ended (a password change or reset elsewhere, or it ran out): the sheet says to
   * sign in again. The account stays in the list; signing in clears this.
   */
  expired?: boolean;
}

// The accounts: a list (ids and usernames) and, per account, its own tokens. All in SecureStore,
// never in plain storage. The entries above stay a copy of the account in use, so the rest of the
// app (and an install from before accounts) reads one session as before. Most recently used first.
const ACCOUNTS_KEY = 'auth.accounts';
const accountKey = (id: string, part: 'access' | 'refresh') => `auth.acct.${id}.${part}`;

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
  if (session.kind === 'user') await saveAccount(session);
}

export async function clearSession(): Promise<void> {
  await Promise.all(Object.values(KEYS).map((key) => SecureStore.deleteItemAsync(key)));
}

/** The accounts kept on this phone, most recently used first. */
export async function loadAccounts(): Promise<AccountEntry[]> {
  const raw = await SecureStore.getItemAsync(ACCOUNTS_KEY);
  if (!raw) return [];
  try {
    const list = JSON.parse(raw) as AccountEntry[];
    return list.filter((a) => typeof a?.id === 'string' && typeof a?.username === 'string');
  } catch {
    return [];
  }
}

/** Keeps a signed-in account (its tokens, and its place first in the list). */
export async function saveAccount(session: Extract<StoredSession, { kind: 'user' }>) {
  const { id, username } = session.user;
  const others = (await loadAccounts()).filter((a) => a.id !== id);
  await Promise.all([
    SecureStore.setItemAsync(accountKey(id, 'access'), session.accessToken),
    SecureStore.setItemAsync(accountKey(id, 'refresh'), session.refreshToken),
    SecureStore.setItemAsync(ACCOUNTS_KEY, JSON.stringify([{ id, username }, ...others])),
  ]);
}

/** Marks a kept account as signed out: kept in the list, to sign in again from the sheet. */
export async function markAccountExpired(id: string): Promise<void> {
  const accounts = await loadAccounts();
  if (!accounts.some((a) => a.id === id)) return;
  await SecureStore.setItemAsync(
    ACCOUNTS_KEY,
    JSON.stringify(accounts.map((a) => (a.id === id ? { ...a, expired: true } : a))),
  );
}

/** One kept account's session, or null if it isn't kept (or its tokens are gone). */
export async function loadAccount(id: string): Promise<StoredSession | null> {
  const account = (await loadAccounts()).find((a) => a.id === id);
  const [accessToken, refreshToken] = await Promise.all([
    SecureStore.getItemAsync(accountKey(id, 'access')),
    SecureStore.getItemAsync(accountKey(id, 'refresh')),
  ]);
  if (!account || !accessToken || !refreshToken) return null;
  return {
    kind: 'user',
    accessToken,
    refreshToken,
    // Only what the list keeps; the profile is read again once the account is in use.
    user: { id, username: account.username, created_at: '' },
  };
}

/** Forgets one account: its tokens and its place in the list. */
export async function removeAccount(id: string): Promise<void> {
  const others = (await loadAccounts()).filter((a) => a.id !== id);
  await Promise.all([
    SecureStore.deleteItemAsync(accountKey(id, 'access')),
    SecureStore.deleteItemAsync(accountKey(id, 'refresh')),
    SecureStore.setItemAsync(ACCOUNTS_KEY, JSON.stringify(others)),
  ]);
}

/** Forgets every account. */
export async function clearAccounts(): Promise<void> {
  const accounts = await loadAccounts();
  await Promise.all(accounts.map((a) => removeAccount(a.id)));
  await SecureStore.deleteItemAsync(ACCOUNTS_KEY);
}
