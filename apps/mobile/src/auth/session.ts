import { Platform } from 'react-native';
import Constants from 'expo-constants';

import { createApiClient } from '@/api/client';
import { ApiError, unwrap } from '@/api/errors';
import type { LoginRequest, PublicUser, SignupRequest, TokenPair } from '@/api/types';
import { API_URL } from '@/lib/env';
import { clearToken, loadToken } from '@/lib/push/tokenStore';
import { clearKnownEmail, saveKnownEmail } from '@/lib/knownEmail';
import { clearPendingEmail } from '@/lib/pendingEmail';
import { clearRecent } from '@/lib/recentSearches';

import { useAuthStore } from './store';
import * as tokenStorage from './tokenStorage';
import type { StoredSession } from './tokenStorage';

/** Client for the auth endpoints: no automatic bearer token, no refresh loop. */
const authApi = createApiClient({ baseUrl: API_URL });

const bearer = (token: string) => ({ Authorization: `Bearer ${token}` });

function anonymousSession(tokens: TokenPair): StoredSession {
  return {
    kind: 'anonymous',
    accessToken: tokens.access_token,
    refreshToken: tokens.refresh_token,
  };
}

function userSession(tokens: TokenPair, user: PublicUser): StoredSession {
  return {
    kind: 'user',
    accessToken: tokens.access_token,
    refreshToken: tokens.refresh_token,
    user,
  };
}

async function applySession(session: StoredSession): Promise<StoredSession> {
  await tokenStorage.saveSession(session);
  useAuthStore.getState().setSession(session);
  if (session.kind === 'user') await syncAccounts();
  return session;
}

/** A kept account's session ended: say so in the list (see `AccountEntry.expired`). */
async function expireAccount(id: string): Promise<void> {
  await tokenStorage.markAccountExpired(id);
  await syncAccounts();
}

/** Reads the kept accounts into the store, for the screens that list them. */
async function syncAccounts(): Promise<void> {
  useAuthStore.getState().setAccounts(await tokenStorage.loadAccounts());
}

function clientPlatform(): 'ios' | 'android' | 'web' {
  return Platform.OS === 'ios' || Platform.OS === 'android' ? Platform.OS : 'web';
}

/** `POST /auth/anonymous`: a fresh device session. */
export async function startAnonymousSession(): Promise<StoredSession> {
  const data = await unwrap(
    authApi.POST('/auth/anonymous', {
      body: {
        platform: clientPlatform(),
        app_version: Constants.expoConfig?.version ?? '0.0.0',
      },
    }),
  );
  return applySession(anonymousSession(data.tokens));
}

/**
 * Run once at launch: restore the stored session, or create an anonymous one on
 * first launch.
 */
export async function bootstrapSession(): Promise<void> {
  const { setStatus, setSession } = useAuthStore.getState();
  setStatus('loading');
  try {
    const stored = await tokenStorage.loadSession();
    if (stored) {
      setSession(stored);
      // A phone signed in before accounts existed: its person becomes the first account.
      if (stored.kind === 'user') await tokenStorage.saveAccount(stored);
      await syncAccounts();
    } else await startAnonymousSession();
    setStatus('ready');
  } catch (error) {
    console.warn('Session bootstrap failed', error);
    setStatus('error');
  }
}

let inflightRefresh: Promise<string | null> | null = null;

/**
 * `POST /auth/refresh`, deduplicated across concurrent 401s (refresh tokens are
 * single-use). If the refresh token is rejected, fall back to a new anonymous session.
 */
export function refreshAccessToken(): Promise<string | null> {
  inflightRefresh ??= doRefresh().finally(() => {
    inflightRefresh = null;
  });
  return inflightRefresh;
}

async function doRefresh(): Promise<string | null> {
  const current = useAuthStore.getState().session;
  if (!current) return null;
  try {
    const data = await unwrap(
      authApi.POST('/auth/refresh', { body: { refresh_token: current.refreshToken } }),
    );
    const next =
      data.kind === 'user' ? userSession(data.tokens, data.user) : anonymousSession(data.tokens);
    return (await applySession(next)).accessToken;
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      // Its session ended (say, its password was changed on another phone): the phone carries on
      // as a visitor, and the account waits in the sheet to sign in again.
      if (current.kind === 'user') await expireAccount(current.user.id);
      return (await startAnonymousSession()).accessToken;
    }
    console.warn('Token refresh failed', error);
    return null;
  }
}

/** Sends the anonymous token, if any, so the device's history is attached to the account. */
function anonymousHeaders() {
  const session = useAuthStore.getState().session;
  return session?.kind === 'anonymous' ? bearer(session.accessToken) : undefined;
}

/**
 * Sends a sign-up or login with the anonymous token. `authApi` doesn't refresh tokens,
 * so if this one was rejected (e.g. it expired), renew it and try once more. Wrong
 * credentials are also a `401`, but trying them again wouldn't help.
 */
async function withAnonymousToken<T>(
  send: (headers: ReturnType<typeof anonymousHeaders>) => Promise<T>,
): Promise<T> {
  const headers = anonymousHeaders();
  try {
    return await send(headers);
  } catch (error) {
    const tokenRejected =
      error instanceof ApiError && error.status === 401 && error.code !== 'invalid_credentials';
    if (!headers || !tokenRejected || !(await refreshAccessToken())) throw error;
    return send(anonymousHeaders());
  }
}

/** A server older than contract 0.31.0 refuses the 18+ field, as any field it doesn't know. */
const refusesAge = (error: unknown) =>
  error instanceof ApiError &&
  error.status === 422 &&
  error.problem?.errors?.some((e) => e.pointer?.endsWith('/age_confirmed')) === true;

export async function signUp(body: SignupRequest): Promise<StoredSession> {
  const send = (sent: SignupRequest) =>
    withAnonymousToken((headers) => unwrap(authApi.POST('/auth/signup', { body: sent, headers })));
  const data = await send(body).catch((error: unknown) => {
    if (!body.age_confirmed || !refusesAge(error)) throw error;
    const older = { ...body };
    delete older.age_confirmed;
    return send(older);
  });
  if ('email' in body && body.email) await saveKnownEmail(data.user.id, body.email);
  return applySession(userSession(data.tokens, data.user));
}

export async function logIn(body: LoginRequest): Promise<StoredSession> {
  const data = await withAnonymousToken((headers) =>
    unwrap(authApi.POST('/auth/login', { body, headers })),
  );
  if ('email' in body && body.email) await saveKnownEmail(data.user.id, body.email);
  return applySession(userSession(data.tokens, data.user));
}

/** Keeps the stored profile in sync after `PATCH /me`. */
export async function updateStoredUser(user: PublicUser): Promise<void> {
  const session = useAuthStore.getState().session;
  if (session?.kind === 'user') await applySession({ ...session, user });
}

/** Best effort: this phone stops getting the person's pushes (the next person to use it gets
 * nothing meant for them). After `DELETE /me` the server dropped them already. */
export async function removePushToken(accessToken: string): Promise<void> {
  try {
    const stored = await loadToken();
    if (stored) {
      await authApi.DELETE('/me/push-token', {
        params: { query: { token: stored.token } },
        headers: bearer(accessToken),
      });
    }
  } catch (error) {
    console.warn('Removing the push token failed', error);
  }
}

/** Revokes a session server-side, best effort: a rejected access token is renewed once. */
async function revoke(session: StoredSession): Promise<void> {
  const send = (accessToken: string, refreshToken: string) =>
    authApi.POST('/auth/logout', {
      body: { refresh_token: refreshToken },
      headers: bearer(accessToken),
    });
  try {
    const first = await send(session.accessToken, session.refreshToken);
    if (first.response.status !== 401 || session.kind !== 'user') return;
    // The access token may have expired (a kept account is not in use): renew it, then revoke.
    const data = await unwrap(
      authApi.POST('/auth/refresh', { body: { refresh_token: session.refreshToken } }),
    );
    await send(data.tokens.access_token, data.tokens.refresh_token);
  } catch (error) {
    console.warn('Logout request failed', error);
  }
}

export type SwitchResult = 'switched' | 'expired' | 'failed';

/**
 * Makes a kept account the one in use. Its refresh token is used (and replaced) first: if that is
 * rejected the account has expired and must sign in again (`expired`); if the server can't be
 * reached nothing changes (`failed`). Everything that depends on who is signed in follows the
 * change of identity (the root layout resets the cache and the saved feed).
 */
export async function switchAccount(id: string): Promise<SwitchResult> {
  const current = useAuthStore.getState().session;
  if (current?.kind === 'user' && current.user.id === id) return 'switched';
  const target = await tokenStorage.loadAccount(id);
  if (!target) {
    await expireAccount(id);
    return 'expired';
  }
  let next: StoredSession;
  try {
    const data = await unwrap(
      authApi.POST('/auth/refresh', { body: { refresh_token: target.refreshToken } }),
    );
    if (data.kind !== 'user') {
      await expireAccount(id);
      return 'expired';
    }
    next = userSession(data.tokens, data.user);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      await expireAccount(id);
      return 'expired';
    }
    console.warn('Switching account failed', error);
    return 'failed';
  }
  // This phone stops getting the previous account's pushes; the next one's follow the change.
  if (current?.kind === 'user') await removePushToken(current.accessToken);
  await applySession(next);
  return 'switched';
}

/** Continues as the account used last, or as a new anonymous device if there is none to use. */
async function continueAfterSignOut(): Promise<void> {
  for (const account of useAuthStore.getState().accounts) {
    if ((await switchAccount(account.id)) === 'switched') return;
  }
  await startAnonymousSession();
}

/**
 * Signs out the account in use only: revoke its session server-side (best effort), forget it, and
 * continue as the next kept account, or as a new anonymous device. After `DELETE /me` the
 * server already revoked it: pass `revoke: false`.
 */
export async function signOut({
  revoke: revokeIt = true,
}: { revoke?: boolean } = {}): Promise<void> {
  const session = useAuthStore.getState().session;
  if (revokeIt && session) {
    await removePushToken(session.accessToken);
    await revoke(session);
  }
  await clearToken().catch(() => undefined);
  if (session?.kind === 'user') {
    await tokenStorage.removeAccount(session.user.id);
    // What this account searched for goes with it.
    await clearRecent(session.user.id);
    await clearPendingEmail(session.user.id);
    await clearKnownEmail(session.user.id);
  }
  await tokenStorage.clearSession();
  useAuthStore.getState().setSession(null);
  await syncAccounts();
  await continueAfterSignOut();
}

/** Signs out of every account on this phone, then continues as a new anonymous device. */
export async function signOutAll(): Promise<void> {
  const session = useAuthStore.getState().session;
  if (session) await removePushToken(session.accessToken);
  if (session) await revoke(session);
  for (const account of await tokenStorage.loadAccounts()) {
    if (session?.kind === 'user' && session.user.id === account.id) continue;
    const kept = await tokenStorage.loadAccount(account.id);
    if (kept) await revoke(kept);
  }
  await clearToken().catch(() => undefined);
  for (const account of await tokenStorage.loadAccounts()) {
    await clearRecent(account.id);
    await clearPendingEmail(account.id);
    await clearKnownEmail(account.id);
  }
  await tokenStorage.clearAccounts();
  await tokenStorage.clearSession();
  useAuthStore.getState().setSession(null);
  await syncAccounts();
  await startAnonymousSession();
}

/**
 * Keeps the new session a password change answers with: every older token of the account is
 * dead (this phone's too), and the stored tokens of the account in use are replaced.
 */
export async function replaceSession(data: { tokens: TokenPair; user: PublicUser }): Promise<void> {
  await applySession(userSession(data.tokens, data.user));
}
