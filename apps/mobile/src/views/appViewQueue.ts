import { useEffect } from 'react';
import { AppState } from 'react-native';

import { api } from '@/api/api';
import { unwrap } from '@/api/errors';

import { createViewQueue } from './viewQueue';

/** Flush interval while the app is in the foreground. */
export const VIEW_FLUSH_INTERVAL_MS = 30_000;

/** The app's view-event queue. */
export const viewQueue = createViewQueue({
  send: async (events) => {
    await unwrap(api.POST('/views', { body: { events }, parseAs: 'text' }));
  },
  isBackground: () => AppState.currentState !== 'active',
});

/**
 * Mount once (root layout): flushes every 30 s and whenever the app leaves the
 * foreground. Events ended by backgrounding flush on enqueue (see `isBackground`).
 */
export function useViewQueueFlushing(): void {
  useEffect(() => {
    const interval = setInterval(() => void viewQueue.flush(), VIEW_FLUSH_INTERVAL_MS);
    const subscription = AppState.addEventListener('change', (state) => {
      if (state !== 'active') void viewQueue.flush();
    });
    return () => {
      clearInterval(interval);
      subscription.remove();
    };
  }, []);
}
