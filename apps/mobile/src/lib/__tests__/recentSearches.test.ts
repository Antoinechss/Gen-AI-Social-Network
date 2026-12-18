import * as SecureStore from 'expo-secure-store';

import {
  clearRecent,
  forgetGenial,
  loadRecent,
  MAX_RECENT,
  rememberGenial,
  type RecentGenial,
} from '../recentSearches';

const genial = (n: number): RecentGenial => ({
  handle: `genial_${n}`,
  name: `Genial ${n}`,
  avatar: `https://cdn.example.com/${n}.jpg`,
});

it('lists the newest first, and a genial found again moves to the top, once', async () => {
  await rememberGenial('sam', genial(1));
  await rememberGenial('sam', genial(2));
  await rememberGenial('sam', genial(1));
  expect((await loadRecent('sam')).map((g) => g.handle)).toEqual(['genial_1', 'genial_2']);
});

it('keeps the last 10 only', async () => {
  for (let n = 1; n <= 13; n++) await rememberGenial('sam', genial(n));
  const list = await loadRecent('sam');
  expect(list).toHaveLength(MAX_RECENT);
  expect(list[0]?.handle).toBe('genial_13');
  expect(list.at(-1)?.handle).toBe('genial_4');
});

it('keeps a list for each account', async () => {
  await rememberGenial('sam', genial(1));
  await rememberGenial('kai', genial(2));
  expect((await loadRecent('sam')).map((g) => g.handle)).toEqual(['genial_1']);
  expect((await loadRecent('kai')).map((g) => g.handle)).toEqual(['genial_2']);
  expect(await loadRecent('anonymous')).toEqual([]);
});

it('forgets one genial, and clears all of an account’s without touching another’s', async () => {
  await rememberGenial('sam', genial(1));
  await rememberGenial('sam', genial(2));
  await rememberGenial('kai', genial(3));
  await forgetGenial('sam', 'genial_1');
  expect((await loadRecent('sam')).map((g) => g.handle)).toEqual(['genial_2']);
  await clearRecent('sam');
  expect(await loadRecent('sam')).toEqual([]);
  expect(await loadRecent('kai')).toHaveLength(1);
});

it('stays under what SecureStore accepts, however long the names', async () => {
  for (let n = 1; n <= 10; n++) {
    await rememberGenial('sam', {
      ...genial(n),
      name: 'N'.repeat(120),
      avatar: `https://cdn.example.com/${'a'.repeat(100)}/${n}.jpg`,
    });
  }
  const stored = (SecureStore.setItemAsync as jest.Mock).mock.lastCall?.[1] as string;
  expect(stored.length).toBeLessThanOrEqual(1800);
  expect((await loadRecent('sam'))[0]?.handle).toBe('genial_10');
});

it('reads nothing from a list it can’t understand', async () => {
  await SecureStore.setItemAsync('recent.search.sam', 'not json');
  expect(await loadRecent('sam')).toEqual([]);
});
