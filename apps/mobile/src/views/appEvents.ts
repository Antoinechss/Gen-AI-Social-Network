import { useEffect } from 'react';
import { AppState } from 'react-native';

import { api } from '@/api/api';
import { unwrap } from '@/api/errors';
import type { AppEvent } from '@/api/types';
import { selectUser, useAuthStore } from '@/auth/store';
import { uuidv4 } from '@/lib/uuid';

import { VIEW_FLUSH_INTERVAL_MS } from './appViewQueue';
import { createViewQueue } from './viewQueue';

/** App opens and closes, batched like view events (`POST /app-events`). */
export const appEventQueue = createViewQueue<AppEvent>({
  send: async (events) => {
    await unwrap(api.POST('/app-events', { body: { events }, parseAs: 'text' }));
  },
  isBackground: () => AppState.currentState !== 'active',
});

/**
 * One use of the app: from when it comes to the foreground until it goes to the
 * background. A passing `inactive` (a call, the control centre) ends nothing.
 */
export function createAppSessions(record: (event: AppEvent) => void) {
  let session: string | null = null;
  const event = (kind: AppEvent['kind'], sessionId: string) =>
    record({
      event_id: uuidv4(),
      kind,
      session_id: sessionId,
      occurred_at: new Date().toISOString(),
    });
  return {
    open() {
      if (session) return;
      session = uuidv4();
      event('app_open', session);
    },
    close() {
      if (!session) return;
      event('app_close', session);
      session = null;
    },
  };
}

/**
 * Mount once (root layout), when there is a session to send them with. Signing in or
 * out starts a new app session and drops what was waiting: nothing recorded as one
 * identity is sent as another, and no session id ties the two together.
 */
export function useAppEvents(ready: boolean): void {
  const identity = useAuthStore((state) => selectUser(state)?.id ?? 'anonymous');
  useEffect(() => {
    if (!ready) return;
    const sessions = createAppSessions((event) => appEventQueue.enqueue(event));
    // A launch in the background isn't a use of the app.
    if (AppState.currentState !== 'background') sessions.open();
    void appEventQueue.flush();
    const interval = setInterval(() => void appEventQueue.flush(), VIEW_FLUSH_INTERVAL_MS);
    const subscription = AppState.addEventListener('change', (state) => {
      if (state === 'active') sessions.open();
      else if (state === 'background') sessions.close();
    });
    return () => {
      clearInterval(interval);
      subscription.remove();
      appEventQueue.clear();
    };
  }, [ready, identity]);
}
