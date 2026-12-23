import { render, screen, waitFor } from '@testing-library/react-native';

import HomeScreen from '@/app/(tabs)/index';
import { useFollowingFeed, useForYouFeed } from '@/api/hooks/feed';
import { selectIdentity, useAuthStore } from '@/auth/store';
import { readFeedCache, writeFeedCache } from '@/lib/feedCache';
import { makePost, resetAuth, userSession } from '@/test/utils';

jest.mock('expo-router', () => ({
  router: { push: jest.fn() },
  useIsFocused: () => true,
}));
jest.mock('@/api/hooks/feed');
// The daily Icons page reads the leaderboard: not part of these tests.
jest.mock('@/components/IconsRow', () => ({ useIcons: () => null }));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));
jest.mock('@/components/FeedPager', () => {
  const { Text } = jest.requireActual('react-native');
  return {
    FeedPager: ({ pages }: { pages: { pages: { items: { id: string }[] }[] } }) => (
      <Text testID="pager">{pages.pages.flatMap((p) => p.items.map((i) => i.id)).join(',')}</Text>
    ),
  };
});

const forYou = jest.mocked(useForYouFeed);
const base = { isFetching: false, isRefetching: false, refetch: jest.fn() };
const saved = { items: [makePost({ id: 'old1' }), makePost({ id: 'old2' })], next_cursor: 'x' };

beforeEach(() => {
  resetAuth(userSession);
  jest.mocked(useFollowingFeed).mockReturnValue({ isPending: true } as never);
});

const identity = () => selectIdentity(useAuthStore.getState()) as string;

it('opens on the saved posts while the feed loads', async () => {
  await writeFeedCache(identity(), saved);
  forYou.mockReturnValue({ ...base, isPending: true, isError: false, data: undefined } as never);
  await render(<HomeScreen />);
  expect(await screen.findByText('old1,old2')).toBeTruthy();
  expect(screen.queryByLabelText('Loading')).toBeNull();
});

it('shows skeletons when nothing was saved', async () => {
  forYou.mockReturnValue({ ...base, isPending: true, isError: false, data: undefined } as never);
  await render(<HomeScreen />);
  expect(screen.getByLabelText('Loading')).toBeTruthy();
  expect(screen.queryByTestId('pager')).toBeNull();
});

it("does not show another person's saved posts", async () => {
  await writeFeedCache('user:someone-else', saved);
  forYou.mockReturnValue({ ...base, isPending: true, isError: false, data: undefined } as never);
  await render(<HomeScreen />);
  expect(screen.getByLabelText('Loading')).toBeTruthy();
});

it('keeps the saved posts, not an error screen, when the phone is offline', async () => {
  await writeFeedCache(identity(), saved);
  forYou.mockReturnValue({
    ...base,
    isPending: false,
    isError: true,
    error: new TypeError('Network request failed'),
    data: undefined,
  } as never);
  await render(<HomeScreen />);
  expect(await screen.findByText('old1,old2')).toBeTruthy();
});

it('saves the first page once the feed has loaded', async () => {
  const fresh = { items: [makePost({ id: 'new1' })], next_cursor: null };
  forYou.mockReturnValue({
    ...base,
    isPending: false,
    isError: false,
    hasNextPage: false,
    isFetchingNextPage: false,
    fetchNextPage: jest.fn(),
    data: { pages: [fresh], pageParams: [undefined] },
  } as never);
  await render(<HomeScreen />);
  await waitFor(async () => expect(await readFeedCache(identity())).toEqual(fresh));
});
