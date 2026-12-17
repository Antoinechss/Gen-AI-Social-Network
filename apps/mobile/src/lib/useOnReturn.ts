import { useEffect, useRef } from 'react';
import { AppState } from 'react-native';

/** How long the app must have been away for what is on screen to count as old. */
export const AWAY_MS = 60 * 1000;

/**
 * Calls `onReturn` when the app comes back after more than a minute in the background (a
 * glance at Control Centre is not being away). While `ready` is false (the screen is under
 * another) the call waits until it is.
 */
export function useOnReturn(onReturn: () => void, ready = true): void {
  const latest = useRef({ onReturn, ready });
  const due = useRef(false);
  useEffect(() => {
    latest.current = { onReturn, ready };
    if (ready && due.current) {
      due.current = false;
      onReturn();
    }
  });
  useEffect(() => {
    let left: number | null = null;
    const subscription = AppState.addEventListener('change', (state) => {
      if (state === 'background') left = Date.now();
      else if (state === 'active' && left !== null) {
        const away = Date.now() - left;
        left = null;
        if (away <= AWAY_MS) return;
        if (latest.current.ready) latest.current.onReturn();
        else due.current = true;
      }
    });
    return () => subscription.remove();
  }, []);
}
