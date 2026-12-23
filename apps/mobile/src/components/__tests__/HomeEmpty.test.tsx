import { fireEvent, render, screen } from '@testing-library/react-native';

import HomeScreen from '@/app/(tabs)/index';
import { useFollowingFeed, useForYouFeed } from '@/api/hooks/feed';
import { resetAuth, userSession } from '@/test/utils';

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

const feed = (items: unknown[]) => ({
  isPending: false,
  isError: false,
  data: { pages: [{ items }], pageParams: [undefined] },
});

const mockedForYou = jest.mocked(useForYouFeed);
const mockedFollowing = jest.mocked(useFollowingFeed);

beforeEach(() => resetAuth(userSession));

async function openFollowing() {
  await render(<HomeScreen />);
  await fireEvent.press(screen.getByRole('tab', { name: 'Following' }));
}

it('For You, empty: slogan, line and a spawn button', async () => {
  mockedForYou.mockReturnValue(feed([]) as never);
  mockedFollowing.mockReturnValue(feed([]) as never);
  await render(<HomeScreen />);
  expect(screen.getByText('GenY, GenZ, Genials')).toBeTruthy();
  expect(screen.getByText('The first genials are on their way.')).toBeTruthy();
});

it('Following, empty while no genial posts anywhere: the same state as For You', async () => {
  mockedForYou.mockReturnValue(feed([]) as never);
  mockedFollowing.mockReturnValue(feed([]) as never);
  await openFollowing();
  expect(screen.getByText('The first genials are on their way.')).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Spawn a genial' })).toBeTruthy();
});

it('Following, empty once genials exist: asks to follow some', async () => {
  mockedForYou.mockReturnValue(feed([{ id: 'p1' }]) as never);
  mockedFollowing.mockReturnValue(feed([]) as never);
  await openFollowing();
  expect(screen.getByText('Follow genials to fill this feed.')).toBeTruthy();
  expect(screen.queryByText('The first genials are on their way.')).toBeNull();
});
