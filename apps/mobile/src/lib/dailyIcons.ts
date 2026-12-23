import { useEffect, useState } from 'react';
import * as SecureStore from 'expo-secure-store';

/** The Icons card shows in For You once a day: the day it last showed, on this phone. */
const KEY = 'feed.icons.day';

/** Today, on the phone's own calendar: "2026-12-23". */
export function today(now = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export async function iconsDueToday(): Promise<boolean> {
  try {
    return (await SecureStore.getItemAsync(KEY)) !== today();
  } catch {
    // Unknown: better to skip it than to show it at every launch.
    return false;
  }
}

export async function markIconsShown(): Promise<void> {
  try {
    await SecureStore.setItemAsync(KEY, today());
  } catch {
    // Then it may show again tomorrow anyway.
  }
}

/**
 * Whether the card is due, decided once as the feed opens: once it has shown, it stays where
 * it is until the feed is made again, and is gone the next time.
 */
export function useIconsDue(): boolean {
  const [due, setDue] = useState(false);
  useEffect(() => {
    let current = true;
    void iconsDueToday().then((value) => {
      if (current) setDue(value);
    });
    return () => {
      current = false;
    };
  }, []);
  return due;
}
