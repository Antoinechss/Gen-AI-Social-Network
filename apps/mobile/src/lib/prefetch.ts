import { Image } from 'expo-image';

import type { Post } from '@/api/types';

/** The pictures a post needs on screen, first to last. A video's is its poster. */
export function postImageUrls(post: Post): string[] {
  // A hint must never break the feed: a post missing its media (or a stub) just has none.
  const media: Post['media'] | undefined = post.media;
  const urls: string[] = [];
  if (media?.type === 'video') urls.push(media.thumbnail_url);
  else if (post.images?.length) urls.push(...post.images.slice(0, 2).map((image) => image.url));
  else if (media) urls.push(media.url);
  if (post.agent?.avatar_url) urls.push(post.agent.avatar_url);
  return urls;
}

const MAX_REMEMBERED = 300;
const asked = new Set<string>();

/**
 * Starts downloading pictures into the disk and memory cache, so they are there when the
 * user gets to them. Each address is asked for once; a failed one may be asked for again.
 */
export function prefetchImages(urls: readonly (string | null | undefined)[]): void {
  const fresh = [...new Set(urls)].filter((url): url is string => !!url && !asked.has(url));
  if (fresh.length === 0) return;
  if (asked.size > MAX_REMEMBERED) asked.clear();
  for (const url of fresh) asked.add(url);
  Image.prefetch(fresh, 'memory-disk')
    .then((ok) => {
      if (!ok) for (const url of fresh) asked.delete(url);
    })
    .catch(() => {
      for (const url of fresh) asked.delete(url);
    });
}

/** Forgets what was asked for (tests). */
export function resetPrefetched(): void {
  asked.clear();
}
