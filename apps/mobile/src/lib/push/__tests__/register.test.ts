import { signOut } from '@/auth/session';
import { createTestQueryClient, mockFetch, resetAuth, route, userSession } from '@/test/utils';

import { setPushProvider, type PushProvider } from '../provider';
import { askForPushNotifications, refreshPushToken } from '../register';
import { loadToken } from '../tokenStore';

const TOKEN = 'ExponentPushToken[abcdefghijklmnopqrstuv]';

function provider(overrides: Partial<PushProvider> = {}): PushProvider {
  return {
    platform: 'android',
    permission: jest.fn(async () => 'granted' as const),
    ask: jest.fn(async () => 'granted' as const),
    token: jest.fn(async () => TOKEN),
    ...overrides,
  };
}

beforeEach(() => {
  createTestQueryClient();
  resetAuth(userSession);
  setPushProvider(null);
});

describe('registering the push token', () => {
  it('does nothing without a provider or a signed-in user', async () => {
    const { requests } = mockFetch(() => ({ status: 204 }));
    expect(await refreshPushToken()).toBe('unavailable');
    setPushProvider(provider());
    resetAuth(null);
    expect(await refreshPushToken()).toBe('unavailable');
    expect(requests).toEqual([]);
  });

  it('sends the token and platform to PUT /me/push-token, once', async () => {
    const { requests } = mockFetch(() => ({ status: 204 }));
    setPushProvider(provider());
    expect(await refreshPushToken()).toBe('registered');
    expect(await refreshPushToken()).toBe('registered');
    expect(requests.map(route)).toEqual(['PUT /me/push-token']);
    expect(requests[0]?.body).toEqual({ token: TOKEN, platform: 'android' });
    expect(requests[0]?.authorization).toBe('Bearer user-access');
  });

  it('sends it again for another person on the same phone', async () => {
    const { requests } = mockFetch(() => ({ status: 204 }));
    setPushProvider(provider());
    await refreshPushToken();
    resetAuth({
      kind: 'user',
      accessToken: 'other-access',
      refreshToken: 'other-refresh',
      user: {
        id: '11111111-2222-4333-8444-555555555555',
        username: 'ana_cooks',
        created_at: '2026-11-02T09:14:00Z',
      },
    });
    await refreshPushToken();
    expect(requests).toHaveLength(2);
  });

  it('never asks on launch, only when told to', async () => {
    mockFetch(() => ({ status: 204 }));
    const undecided = provider({ permission: jest.fn(async () => 'undetermined' as const) });
    setPushProvider(undecided);
    expect(await refreshPushToken()).toBe('denied');
    expect(undecided.ask).not.toHaveBeenCalled();
    expect(await askForPushNotifications()).toBe('registered');
    expect(undecided.ask).toHaveBeenCalledTimes(1);
  });

  it('does not ask again once the person said no', async () => {
    const { requests } = mockFetch(() => ({ status: 204 }));
    const refused = provider({ permission: jest.fn(async () => 'denied' as const) });
    setPushProvider(refused);
    expect(await askForPushNotifications()).toBe('denied');
    expect(refused.ask).not.toHaveBeenCalled();
    expect(requests).toEqual([]);
  });

  it('survives a failing request and a phone with no token', async () => {
    mockFetch(() => ({ status: 500, body: undefined }));
    setPushProvider(provider());
    expect(await refreshPushToken()).toBe('unavailable');
    expect(await loadToken()).toBeNull();
    setPushProvider(provider({ token: jest.fn(async () => null) }));
    expect(await refreshPushToken()).toBe('no-token');
  });
});

describe('signing out', () => {
  it('removes this phone’s token, and forgets it', async () => {
    const { requests } = mockFetch((req) =>
      req.path === '/auth/anonymous'
        ? {
            status: 201,
            body: {
              kind: 'anonymous',
              tokens: {
                token_type: 'Bearer',
                access_token: 'after-access',
                access_token_expires_in: 3600,
                refresh_token: 'after-refresh',
                refresh_token_expires_in: 7776000,
              },
            },
          }
        : { status: 204 },
    );
    setPushProvider(provider());
    await refreshPushToken();
    await signOut();
    const removal = requests.find((r) => r.method === 'DELETE');
    expect(removal?.path).toBe('/me/push-token');
    expect(decodeURIComponent(removal?.search ?? '')).toBe(`?token=${TOKEN}`);
    expect(removal?.authorization).toBe('Bearer user-access');
    expect(await loadToken()).toBeNull();
  });
});
