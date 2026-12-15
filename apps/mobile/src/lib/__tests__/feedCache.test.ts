import { File, Paths } from 'expo-file-system';

import type { PostPage } from '@/api/types';
import { makePost } from '@/test/utils';

import { clearFeedCache, FEED_CACHE_MAX_AGE_MS, readFeedCache, writeFeedCache } from '../feedCache';

const page: PostPage = { items: [makePost({ id: 'a' }), makePost({ id: 'b' })], next_cursor: 'c2' };
const NOW = 1_800_000_000_000;

it('gives back what was saved for the same person', async () => {
  await writeFeedCache('user:1', page, NOW);
  expect(await readFeedCache('user:1', NOW + 1000)).toEqual(page);
});

it("never shows one person's feed to another", async () => {
  await writeFeedCache('user:1', page, NOW);
  expect(await readFeedCache('user:2', NOW)).toBeNull();
  expect(await readFeedCache('anonymous', NOW)).toBeNull();
});

it('lets a day go by, no more', async () => {
  await writeFeedCache('anonymous', page, NOW);
  expect(await readFeedCache('anonymous', NOW + FEED_CACHE_MAX_AGE_MS)).toEqual(page);
  expect(await readFeedCache('anonymous', NOW + FEED_CACHE_MAX_AGE_MS + 1)).toBeNull();
});

it('keeps nothing when the page is empty, and nothing when cleared', async () => {
  await writeFeedCache('anonymous', page, NOW);
  await writeFeedCache('anonymous', { items: [], next_cursor: null }, NOW);
  expect(await readFeedCache('anonymous', NOW)).toEqual(page);
  await clearFeedCache();
  expect(await readFeedCache('anonymous', NOW)).toBeNull();
});

it('takes a file it cannot read for no file', async () => {
  const file = new File(Paths.cache, 'genials-for-you.v1.json');
  file.create();
  await file.write('{not json');
  expect(await readFeedCache('anonymous', NOW)).toBeNull();
  await file.write(JSON.stringify({ v: 2, identity: 'anonymous', savedAt: NOW, page }));
  expect(await readFeedCache('anonymous', NOW)).toBeNull();
});
