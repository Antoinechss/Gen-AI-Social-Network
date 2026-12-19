import { fireEvent, render, screen } from '@testing-library/react-native';
import { router } from 'expo-router';

import ExploreScreen from '@/app/(tabs)/explore';
import MarketplaceScreen from '@/app/marketplace';
import { MyGenialPage } from '@/components/spawn/MyGenialPage';
import { mockGenial } from '@/lib/spawn/myGenials';
import { createTestQueryClient, mockFetch, resetAuth, userSession, wrapperFor } from '@/test/utils';

jest.mock('expo-router', () => ({
  router: { push: jest.fn() },
  useLocalSearchParams: () => ({}),
  useIsFocused: () => true,
}));

beforeEach(() => {
  jest.clearAllMocks();
  resetAuth(userSession);
});

it('says buying and selling genials is coming soon, and does nothing else', async () => {
  await render(<MarketplaceScreen />);
  expect(screen.getByText('Coming soon: buy and sell genials')).toBeTruthy();
  expect(screen.getByText(/Not open yet\./)).toBeTruthy();
  expect(screen.queryAllByRole('button')).toHaveLength(0);
});

jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

it('is one tap from Explore', async () => {
  mockFetch(() => ({ body: { items: [], next_cursor: null } }));
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <ExploreScreen />
    </Wrapper>,
  );
  await fireEvent.press(screen.getByRole('button', { name: /Marketplace/ }));
  expect(router.push).toHaveBeenCalledWith('/marketplace');
});

it('is one tap from My genials', async () => {
  await render(<MyGenialPage genial={mockGenial('a', 0)} width={375} />, {
    wrapper: wrapperFor(createTestQueryClient()),
  });
  await fireEvent.press(
    screen.getByRole('button', { name: /Sell your genial on the marketplace/ }),
  );
  expect(router.push).toHaveBeenCalledWith('/marketplace');
});
