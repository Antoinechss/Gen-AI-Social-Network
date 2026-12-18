import * as SecureStore from 'expo-secure-store';

import { loadPendingEmail, savePendingEmail } from '@/lib/pendingEmail';
import { loadRecent, rememberGenial } from '@/lib/recentSearches';
import { mockFetch, problem, resetAuth, route, userSession } from '@/test/utils';

import { logIn, refreshAccessToken, signOut, signOutAll, switchAccount } from '../session';
import { selectIdentity, useAuthStore } from '../store';
import {
  loadAccount,
  loadAccounts,
  MAX_ACCOUNTS,
  saveAccount,
  saveSession,
  type StoredSession,
} from '../tokenStorage';

type UserSession = Extract<StoredSession, { kind: 'user' }>;

const sam = userSession as UserSession;
const kai: UserSession = {
  kind: 'user',
  accessToken: 'kai-access',
  refreshToken: 'kai-refresh',
  user: {
    id: '9b1d5c3e-2f4a-4c6b-8d7e-1a2b3c4d5e6f',
    username: 'kai_cooks',
    created_at: '2026-11-05T09:00:00Z',
  },
};

const tokens = (prefix: string) => ({
  token_type: 'Bearer',
  access_token: `${prefix}-access`,
  access_token_expires_in: 3600,
  refresh_token: `${prefix}-refresh`,
  refresh_token_expires_in: 7776000,
});

/** Signed in as Sam, with Kai kept too. */
async function twoAccounts() {
  await saveAccount(kai);
  await saveSession(sam);
  resetAuth(sam);
  useAuthStore.getState().setAccounts(await loadAccounts());
}

const refreshAs = (who: UserSession, prefix: string) => ({
  body: { kind: 'user', tokens: tokens(prefix), user: who.user },
});

const anonymous = {
  status: 201,
  body: { kind: 'anonymous', tokens: tokens('anon') },
};

beforeEach(() => resetAuth());

describe('the accounts kept on the phone', () => {
  it('keeps each account’s tokens apart, most recently used first, in SecureStore only', async () => {
    await saveSession(kai);
    await saveSession(sam);

    expect((await loadAccounts()).map((a) => a.username)).toEqual(['sam_eats', 'kai_cooks']);
    await expect(loadAccount(kai.user.id)).resolves.toMatchObject({
      accessToken: 'kai-access',
      refreshToken: 'kai-refresh',
    });
    const keys = (SecureStore.setItemAsync as jest.Mock).mock.calls.map(([key]) => key as string);
    expect(keys.some((key) => key.includes(kai.user.id))).toBe(true);
    expect(MAX_ACCOUNTS).toBe(10);
  });

  it('does not keep an anonymous session as an account', async () => {
    await saveSession({ kind: 'anonymous', accessToken: 'a', refreshToken: 'b' });
    await expect(loadAccounts()).resolves.toEqual([]);
  });
});

describe('adding an account', () => {
  it('signs in without signing out the others, and without sending their token', async () => {
    await saveSession(sam);
    resetAuth(sam);
    const { requests } = mockFetch(() => ({
      body: { kind: 'user', tokens: tokens('kai'), user: kai.user },
    }));

    await logIn({ method: 'email', email: 'kai@example.com', password: 'a long password' });

    expect(requests.map(route)).toEqual(['POST /auth/login']);
    expect(requests[0]?.authorization).toBeNull();
    expect(useAuthStore.getState().session).toMatchObject({ user: { username: 'kai_cooks' } });
    expect(useAuthStore.getState().accounts.map((a) => a.username)).toEqual([
      'kai_cooks',
      'sam_eats',
    ]);
    await expect(loadAccount(sam.user.id)).resolves.toMatchObject({
      refreshToken: 'user-refresh',
    });
  });
});

describe('switchAccount', () => {
  it('uses the chosen account’s own token, and the identity changes with it', async () => {
    await twoAccounts();
    const before = selectIdentity(useAuthStore.getState());
    const { requests } = mockFetch(() => refreshAs(kai, 'kai2'));

    await expect(switchAccount(kai.user.id)).resolves.toBe('switched');

    expect(requests.map(route)).toEqual(['POST /auth/refresh']);
    expect(requests[0]?.body).toEqual({ refresh_token: 'kai-refresh' });
    const state = useAuthStore.getState();
    expect(state.session).toMatchObject({
      accessToken: 'kai2-access',
      user: { username: 'kai_cooks' },
    });
    expect(selectIdentity(state)).not.toBe(before);
    expect(state.accounts.map((a) => a.username)).toEqual(['kai_cooks', 'sam_eats']);
    // The one left is untouched, ready to come back to.
    await expect(loadAccount(sam.user.id)).resolves.toMatchObject({
      refreshToken: 'user-refresh',
    });
    await expect(SecureStore.getItemAsync('auth.refresh_token')).resolves.toBe('kai2-refresh');
  });

  it('asks the account to sign in again when its session has expired, and changes nothing', async () => {
    await twoAccounts();
    mockFetch(() => problem(401, 'invalid_token'));

    await expect(switchAccount(kai.user.id)).resolves.toBe('expired');

    expect(useAuthStore.getState().session).toMatchObject({ user: { username: 'sam_eats' } });
    expect((await loadAccounts()).map((a) => a.username)).toContain('kai_cooks');
  });

  it('marks that account “signed out” in the list instead of dropping it, until it signs in again', async () => {
    await twoAccounts();
    mockFetch(() => problem(401, 'invalid_token'));

    await switchAccount(kai.user.id);

    expect((await loadAccounts()).find((a) => a.id === kai.user.id)).toMatchObject({
      expired: true,
    });
    expect(useAuthStore.getState().accounts.find((a) => a.id === kai.user.id)?.expired).toBe(true);
    expect((await loadAccounts()).find((a) => a.id === sam.user.id)?.expired).toBeUndefined();

    // Signing in again keeps it, whole.
    await saveAccount(kai);
    expect((await loadAccounts()).find((a) => a.id === kai.user.id)?.expired).toBeUndefined();
  });

  it('marks the account in use too when its own session is rejected (its password changed elsewhere)', async () => {
    await twoAccounts();
    mockFetch((req) =>
      route(req) === 'POST /auth/refresh' ? problem(401, 'token_expired') : anonymous,
    );

    await refreshAccessToken();

    expect(useAuthStore.getState().session?.kind).toBe('anonymous');
    expect((await loadAccounts()).find((a) => a.id === sam.user.id)).toMatchObject({
      expired: true,
    });
  });

  it('stays on the current account when the server can’t be reached', async () => {
    await twoAccounts();
    jest.spyOn(console, 'warn').mockImplementation(() => undefined);
    mockFetch(() => {
      throw new TypeError('Network request failed');
    });

    await expect(switchAccount(kai.user.id)).resolves.toBe('failed');
    expect(useAuthStore.getState().session).toMatchObject({ user: { username: 'sam_eats' } });
  });

  it('does nothing for the account already in use', async () => {
    await twoAccounts();
    const { requests } = mockFetch(() => ({ status: 500 }));
    await expect(switchAccount(sam.user.id)).resolves.toBe('switched');
    expect(requests).toHaveLength(0);
  });
});

describe('signing out', () => {
  const livia = { handle: 'livia', name: 'Livia', avatar: null };

  it('forgets what the account searched for, and keeps the other account’s', async () => {
    await twoAccounts();
    await rememberGenial(sam.user.id, livia);
    await rememberGenial(kai.user.id, livia);
    mockFetch((req) =>
      route(req) === 'POST /auth/logout' ? { status: 204 } : refreshAs(kai, 'kai2'),
    );

    await signOut();

    await expect(loadRecent(sam.user.id)).resolves.toEqual([]);
    await expect(loadRecent(kai.user.id)).resolves.toEqual([livia]);
  });

  it('forgets an address that was waiting for its code', async () => {
    await twoAccounts();
    await savePendingEmail(sam.user.id, 'new@example.com');
    await savePendingEmail(kai.user.id, 'other@example.com');
    mockFetch((req) =>
      route(req) === 'POST /auth/logout' ? { status: 204 } : refreshAs(kai, 'kai2'),
    );

    await signOut();

    await expect(loadPendingEmail(sam.user.id)).resolves.toBeNull();
    await expect(loadPendingEmail(kai.user.id)).resolves.toBe('other@example.com');

    mockFetch((req) => (route(req) === 'POST /auth/logout' ? { status: 204 } : anonymous));
    await signOutAll();
    await expect(loadPendingEmail(kai.user.id)).resolves.toBeNull();
  });

  it('forgets every account’s searches when signing out of all', async () => {
    await twoAccounts();
    await rememberGenial(sam.user.id, livia);
    await rememberGenial(kai.user.id, livia);
    mockFetch((req) => (route(req) === 'POST /auth/logout' ? { status: 204 } : anonymous));

    await signOutAll();

    await expect(loadRecent(sam.user.id)).resolves.toEqual([]);
    await expect(loadRecent(kai.user.id)).resolves.toEqual([]);
  });

  it('signs out only the current account, and continues as the other', async () => {
    await twoAccounts();
    const { requests } = mockFetch((req) =>
      route(req) === 'POST /auth/logout' ? { status: 204 } : refreshAs(kai, 'kai2'),
    );

    await signOut();

    expect(requests.map(route)).toEqual(['POST /auth/logout', 'POST /auth/refresh']);
    expect(requests[0]?.body).toEqual({ refresh_token: 'user-refresh' });
    expect(useAuthStore.getState().session).toMatchObject({ user: { username: 'kai_cooks' } });
    expect(useAuthStore.getState().accounts.map((a) => a.username)).toEqual(['kai_cooks']);
    await expect(loadAccount(sam.user.id)).resolves.toBeNull();
  });

  it('continues anonymously when it was the only account', async () => {
    await saveSession(sam);
    resetAuth(sam);
    mockFetch((req) => (route(req) === 'POST /auth/logout' ? { status: 204 } : anonymous));

    await signOut();

    expect(useAuthStore.getState().session).toMatchObject({ kind: 'anonymous' });
    expect(useAuthStore.getState().accounts).toEqual([]);
  });

  it('signs out of every account, revoking each one’s session', async () => {
    await twoAccounts();
    const { requests } = mockFetch((req) =>
      route(req) === 'POST /auth/logout' ? { status: 204 } : anonymous,
    );

    await signOutAll();

    const logouts = requests.filter((r) => route(r) === 'POST /auth/logout');
    expect(logouts.map((r) => (r.body as { refresh_token: string }).refresh_token).sort()).toEqual([
      'kai-refresh',
      'user-refresh',
    ]);
    expect(useAuthStore.getState().session).toMatchObject({ kind: 'anonymous' });
    expect(useAuthStore.getState().accounts).toEqual([]);
    await expect(loadAccounts()).resolves.toEqual([]);
  });
});
