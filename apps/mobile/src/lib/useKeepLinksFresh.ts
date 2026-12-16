import { useEffect, useState } from 'react';
import { AppState } from 'react-native';
import { useIsFocused } from 'expo-router';

/** The links the API signs for its owner last ten minutes: read again well before that. */
export const LINK_REFRESH_MS = 8 * 60 * 1000;
/** Coming back to a screen whose links are younger than this needs no new read. */
const FRESH_MS = 60 * 1000;

/** The picture's file, the same in every link made for it: what a cache can know it by. */
export function stableKey(uri: string): string {
  const path = uri.split('?')[0] ?? uri;
  return path.split('/').pop() || uri;
}

/**
 * Keeps the signed picture links of a screen alive: they are read again when the screen comes
 * back into view or the app comes back to the foreground (if the last read is more than a minute
 * old), and every eight minutes while it stays in view. A screen that isn't showing, or an app
 * in the background, reads nothing.
 */
export function useKeepLinksFresh({
  refetch,
  updatedAt,
  enabled = true,
}: {
  refetch: () => unknown;
  /** When the links were last read (`dataUpdatedAt`), 0 if never. */
  updatedAt: number;
  enabled?: boolean;
}) {
  const focused = useIsFocused();
  const [foreground, setForeground] = useState(AppState.currentState === 'active');
  useEffect(() => {
    const subscription = AppState.addEventListener('change', (state) =>
      setForeground(state === 'active'),
    );
    return () => subscription.remove();
  }, []);

  const showing = enabled && focused && foreground;
  useEffect(() => {
    if (!showing) return;
    // Never read yet (0): the first read is on its way, and asking again would restart it.
    if (updatedAt > 0 && Date.now() - updatedAt > FRESH_MS) void refetch();
    const timer = setInterval(() => void refetch(), LINK_REFRESH_MS);
    return () => clearInterval(timer);
    // `updatedAt` is read when the screen comes into view, not a reason to start over.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [showing, refetch]);
}
