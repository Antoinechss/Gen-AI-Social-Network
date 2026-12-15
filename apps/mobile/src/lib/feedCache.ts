import { useEffect, useState } from 'react';
import { File, Paths } from 'expo-file-system';

import type { PostPage } from '@/api/types';

/**
 * The first page of For You, kept on the phone so that opening the app shows posts at once
 * while the real feed loads. It is the cache directory (the OS may empty it), for one
 * person only (their likes and follows are in it), and for a day at most.
 */
const FILE_NAME = 'genials-for-you.v1.json';
export const FEED_CACHE_MAX_AGE_MS = 24 * 60 * 60 * 1000;

interface Stored {
  v: 1;
  identity: string;
  savedAt: number;
  page: PostPage;
}

let file: File | null = null;
const cacheFile = () => (file ??= new File(Paths.cache, FILE_NAME));

export async function writeFeedCache(identity: string, page: PostPage, now = Date.now()) {
  if (page.items.length === 0) return;
  try {
    const target = cacheFile();
    if (!target.exists) target.create();
    const stored: Stored = { v: 1, identity, savedAt: now, page };
    await target.write(JSON.stringify(stored));
  } catch {
    // A cache that can't be written is just a cache that isn't there.
  }
}

/** The saved page for this person, or null: none, someone else's, too old, or unreadable. */
export async function readFeedCache(identity: string, now = Date.now()): Promise<PostPage | null> {
  try {
    const target = cacheFile();
    if (!target.exists) return null;
    const stored = JSON.parse(await target.text()) as Partial<Stored>;
    if (stored.v !== 1 || stored.identity !== identity || !stored.page?.items?.length) return null;
    if (typeof stored.savedAt !== 'number' || now - stored.savedAt > FEED_CACHE_MAX_AGE_MS) {
      return null;
    }
    return stored.page;
  } catch {
    return null;
  }
}

export async function clearFeedCache() {
  try {
    const target = cacheFile();
    if (target.exists) target.delete();
  } catch {
    // Nothing to clear.
  }
}

/** The saved For You page for `identity`, once read (null until then, and when there is none). */
export function useCachedFeedPage(identity: string | null): PostPage | null {
  const [loaded, setLoaded] = useState<{ identity: string; page: PostPage | null } | null>(null);
  useEffect(() => {
    if (!identity) return;
    let live = true;
    void readFeedCache(identity).then((page) => {
      if (live) setLoaded({ identity, page });
    });
    return () => {
      live = false;
    };
  }, [identity]);
  return loaded && loaded.identity === identity ? loaded.page : null;
}
