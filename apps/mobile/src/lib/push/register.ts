import { api } from '@/api/api';
import { unwrap } from '@/api/errors';
import { useAuthStore } from '@/auth/store';

import { getPushProvider } from './provider';
import { loadToken, saveToken } from './tokenStore';

export type PushResult = 'registered' | 'unavailable' | 'denied' | 'no-token';

/**
 * Sends this phone's Expo push token to `PUT /me/push-token` (a signed-in user only). With
 * `ask`, the person is asked first if they haven't answered; without it, nothing is asked and
 * only a permission already granted registers. Never throws.
 */
export async function registerPushToken({ ask }: { ask: boolean }): Promise<PushResult> {
  const provider = getPushProvider();
  const session = useAuthStore.getState().session;
  if (!provider || session?.kind !== 'user' || !session.user) return 'unavailable';
  try {
    let permission = await provider.permission();
    if (permission === 'undetermined' && ask) permission = await provider.ask();
    if (permission !== 'granted') return 'denied';
    const token = await provider.token();
    if (!token) return 'no-token';
    const known = await loadToken();
    if (known?.token !== token || known.userId !== session.user.id) {
      await unwrap(api.PUT('/me/push-token', { body: { token, platform: provider.platform } }));
      await saveToken({ userId: session.user.id, token });
    }
    return 'registered';
  } catch {
    return 'unavailable';
  }
}

/** Asks for permission (once) and registers: right after a spawn starts, when it matters. */
export function askForPushNotifications(): Promise<PushResult> {
  return registerPushToken({ ask: true });
}

/** On launch and sign-in: registers if the person already said yes; never asks. */
export function refreshPushToken(): Promise<PushResult> {
  return registerPushToken({ ask: false });
}
