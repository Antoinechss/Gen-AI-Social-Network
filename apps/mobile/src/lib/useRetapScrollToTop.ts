import type { RefObject } from 'react';
import * as ExpoRouter from 'expo-router';

type Scrollable = Parameters<typeof ExpoRouter.useScrollToTop>[0];

/**
 * Tapping the tab you are already on scrolls its list back to the top, like Instagram and
 * TikTok. The bottom bar already announces every tab tap (`tabPress`); this listens for it.
 * On a screen that isn't inside a tab (a profile opened from the feed) it does nothing.
 */
export function useRetapScrollToTop(ref: RefObject<unknown>): void {
  ExpoRouter.useScrollToTop(ref as Scrollable);
}
