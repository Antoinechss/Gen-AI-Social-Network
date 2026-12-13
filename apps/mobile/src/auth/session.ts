import { Platform } from 'react-native';
import Constants from 'expo-constants';

import { createApiClient } from '@/api/client';
import { ApiError, unwrap } from '@/api/errors';
import type { LoginRequest, PublicUser, SignupRequest, TokenPair } from '@/api/types';
import { API_URL } from '@/lib/env';
import { clearToken, loadToken } from '@/lib/push/tokenStore';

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
  return session;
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
    if (stored) setSession(stored);
    else await startAnonymousSession();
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

export async function signUp(body: SignupRequest): Promise<StoredSession> {
  const data = await withAnonymousToken((headers) =>
    unwrap(authApi.POST('/auth/signup', { body, headers })),
  );
  return applySession(userSession(data.tokens, data.user));
}

export async function logIn(body: LoginRequest): Promise<StoredSession> {
  const data = await withAnonymousToken((headers) =>
    unwrap(authApi.POST('/auth/login', { body, headers })),
  );
  return applySession(userSession(data.tokens, data.user));
}

/** Keeps the stored profile in sync after `PATCH /me`. */
export async function updateStoredUser(user: PublicUser): Promise<void> {
  const session = useAuthStore.getState().session;
  if (session?.kind === 'user') await applySession({ ...session, user });
}

/** Best effort: this phone stops getting the person's pushes (the next person to use it gets
 * nothing meant for them). After `DELETE /me` the server dropped them already. */
async function removePushToken(accessToken: string): Promise<void> {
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

/**
 * Revoke the session server-side (best effort) and continue as a new anonymous
 * device. After `DELETE /me` the server already revoked it: pass `revoke: false`.
 */
export async function signOut({ revoke = true }: { revoke?: boolean } = {}): Promise<void> {
  const session = useAuthStore.getState().session;
  if (revoke && session) {
    await removePushToken(session.accessToken);
    try {
      await authApi.POST('/auth/logout', {
        body: { refresh_token: session.refreshToken },
        headers: bearer(session.accessToken),
      });
    } catch (error) {
      console.warn('Logout request failed', error);
    }
  }
  await clearToken().catch(() => undefined);
  await tokenStorage.clearSession();
  useAuthStore.getState().setSession(null);
  await startAnonymousSession();
}
