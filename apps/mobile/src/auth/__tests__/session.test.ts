import * as SecureStore from 'expo-secure-store';

import { anonymousSession, mockFetch, problem, resetAuth, route, userSession } from '@/test/utils';

import { bootstrapSession, logIn, refreshAccessToken, signOut, signUp } from '../session';
import { useAuthStore } from '../store';
import { loadSession, saveSession } from '../tokenStorage';

const tokens = (prefix: string) => ({
  token_type: 'Bearer',
  access_token: `${prefix}-access`,
  access_token_expires_in: 3600,
  refresh_token: `${prefix}-refresh`,
  refresh_token_expires_in: 7776000,
});

beforeEach(() => resetAuth());

describe('bootstrapSession', () => {
  it('creates an anonymous session on first launch and stores its tokens securely', async () => {
    const { requests } = mockFetch((req) =>
      route(req) === 'POST /auth/anonymous'
        ? { status: 201, body: { kind: 'anonymous', tokens: tokens('new') } }
        : { status: 404 },
    );

    await bootstrapSession();

    expect(requests.map(route)).toEqual(['POST /auth/anonymous']);
    expect(requests[0]?.authorization).toBeNull();
    expect(requests[0]?.body).toMatchObject({ platform: 'ios' });
    expect(useAuthStore.getState()).toMatchObject({
      status: 'ready',
      session: { kind: 'anonymous', accessToken: 'new-access', refreshToken: 'new-refresh' },
    });
    expect(SecureStore.setItemAsync).toHaveBeenCalledWith('auth.refresh_token', 'new-refresh');
    await expect(loadSession()).resolves.toMatchObject({ kind: 'anonymous' });
  });

  it('restores a stored session without calling the API', async () => {
    await saveSession(userSession);
    const { requests } = mockFetch(() => ({ status: 500 }));

    await bootstrapSession();

    expect(requests).toHaveLength(0);
    expect(useAuthStore.getState().session).toEqual(userSession);
  });

  it('reports an error when the server is unreachable', async () => {
    jest.spyOn(console, 'warn').mockImplementation(() => undefined);
    mockFetch(() => {
      throw new TypeError('Network request failed');
    });

    await bootstrapSession();

    expect(useAuthStore.getState().status).toBe('error');
  });
});

describe('refreshAccessToken', () => {
  it('shares one refresh between concurrent callers (refresh tokens are single-use)', async () => {
    resetAuth(userSession);
    const { requests } = mockFetch(() => ({
      body: {
        kind: 'user',
        tokens: tokens('next'),
        user: userSession.kind === 'user' && userSession.user,
      },
    }));

    const results = await Promise.all([refreshAccessToken(), refreshAccessToken()]);

    expect(results).toEqual(['next-access', 'next-access']);
    expect(requests.map(route)).toEqual(['POST /auth/refresh']);
    expect(requests[0]?.body).toEqual({ refresh_token: 'user-refresh' });
    expect(useAuthStore.getState().session).toMatchObject({
      kind: 'user',
      refreshToken: 'next-refresh',
    });
  });

  it('falls back to a new anonymous session when the refresh token is rejected', async () => {
    resetAuth(userSession);
    const { requests } = mockFetch((req) =>
      route(req) === 'POST /auth/refresh'
        ? problem(401, 'token_expired')
        : { status: 201, body: { kind: 'anonymous', tokens: tokens('anon2') } },
    );

    await expect(refreshAccessToken()).resolves.toBe('anon2-access');
    expect(requests.map(route)).toEqual(['POST /auth/refresh', 'POST /auth/anonymous']);
    expect(useAuthStore.getState().session?.kind).toBe('anonymous');
  });
});

describe('signUp', () => {
  it('sends the anonymous token so device history moves to the account', async () => {
    resetAuth(anonymousSession);
    const { requests } = mockFetch(() => ({
      status: 201,
      body: {
        kind: 'user',
        tokens: tokens('u'),
        user: userSession.kind === 'user' && userSession.user,
      },
    }));

    await signUp({
      method: 'email',
      email: 'sam@example.com',
      password: 'correct-horse',
      username: 'sam_eats',
    });

    expect(requests[0]).toMatchObject({
      path: '/auth/signup',
      authorization: 'Bearer anon-access',
    });
    expect(useAuthStore.getState().session).toMatchObject({
      kind: 'user',
      user: { username: 'sam_eats' },
    });
  });
});

describe('signUp with the 18+ box', () => {
  const body = {
    method: 'email',
    email: 'sam@example.com',
    password: 'correct-horse',
    username: 'sam_eats',
    age_confirmed: true,
  } as const;
  const created = () => ({
    status: 201,
    body: {
      kind: 'user',
      tokens: tokens('u'),
      user: userSession.kind === 'user' && userSession.user,
    },
  });

  it('sends it', async () => {
    resetAuth(anonymousSession);
    const { requests } = mockFetch(created);
    await signUp(body);
    expect(requests).toHaveLength(1);
    expect(requests[0]?.body).toMatchObject({ age_confirmed: true });
  });

  it('leaves it out for a server too old to know it', async () => {
    resetAuth(anonymousSession);
    const { requests } = mockFetch((req) =>
      (req.body as { age_confirmed?: boolean }).age_confirmed
        ? {
            status: 422,
            body: {
              type: 'about:blank',
              title: 'Invalid request',
              status: 422,
              code: 'validation_error',
              errors: [{ pointer: '/age_confirmed', message: 'Extra inputs are not permitted' }],
            },
          }
        : created(),
    );
    await signUp(body);
    expect(requests).toHaveLength(2);
    expect(requests[1]?.body).not.toHaveProperty('age_confirmed');
    expect(useAuthStore.getState().session).toMatchObject({ kind: 'user' });
  });
});

describe('logIn', () => {
  const credentials = {
    method: 'email',
    email: 'sam@example.com',
    password: 'correct-horse',
  } as const;

  it('renews an expired anonymous token and tries once more', async () => {
    resetAuth(anonymousSession);
    const { requests } = mockFetch((req) => {
      if (route(req) === 'POST /auth/refresh') {
        return { body: { kind: 'anonymous', tokens: tokens('fresh') } };
      }
      if (req.authorization === 'Bearer anon-access') return problem(401, 'token_expired');
      return {
        body: {
          kind: 'user',
          tokens: tokens('u'),
          user: userSession.kind === 'user' && userSession.user,
        },
      };
    });

    await logIn(credentials);

    expect(requests.map((req) => [route(req), req.authorization])).toEqual([
      ['POST /auth/login', 'Bearer anon-access'],
      ['POST /auth/refresh', null],
      ['POST /auth/login', 'Bearer fresh-access'],
    ]);
    expect(useAuthStore.getState().session).toMatchObject({ kind: 'user' });
  });

  it('does not retry wrong credentials', async () => {
    resetAuth(anonymousSession);
    const { requests } = mockFetch(() => problem(401, 'invalid_credentials'));

    await expect(logIn(credentials)).rejects.toMatchObject({ code: 'invalid_credentials' });

    expect(requests.map(route)).toEqual(['POST /auth/login']);
    expect(useAuthStore.getState().session).toEqual(anonymousSession);
  });
});

describe('signOut', () => {
  it('revokes the refresh token and continues anonymously', async () => {
    resetAuth(userSession);
    await saveSession(userSession);
    const { requests } = mockFetch((req) =>
      route(req) === 'POST /auth/logout'
        ? { status: 204 }
        : { status: 201, body: { kind: 'anonymous', tokens: tokens('after') } },
    );

    await signOut();

    expect(requests.map(route)).toEqual(['POST /auth/logout', 'POST /auth/anonymous']);
    expect(requests[0]).toMatchObject({
      authorization: 'Bearer user-access',
      body: { refresh_token: 'user-refresh' },
    });
    expect(useAuthStore.getState().session).toMatchObject({
      kind: 'anonymous',
      accessToken: 'after-access',
    });
    await expect(loadSession()).resolves.toMatchObject({ kind: 'anonymous' });
  });
});
