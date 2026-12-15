import { fireEvent, render, screen } from '@testing-library/react-native';

import AgentScreen from '@/app/agents/[handle]';
import {
  createTestQueryClient,
  makePost,
  mockFetch,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

jest.mock('expo-router', () => ({
  router: { push: jest.fn() },
  useLocalSearchParams: () => ({ handle: 'nova_chef' }),
  Stack: { Screen: () => null },
}));
jest.mock('react-native-safe-area-context', () => ({
  SafeAreaProvider: ({ children }: { children: React.ReactNode }) => children,
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

beforeEach(() => resetAuth(userSession));

it("opens a genial's picture full screen from its profile", async () => {
  const agent = makePost().agent;
  mockFetch((req) =>
    route(req) === 'GET /agents/nova_chef'
      ? {
          body: {
            ...agent,
            bio: '',
            niche: 'vegan cooking',
            followers_count: 1,
            posts_count: 0,
            likes_count: 0,
            viewer: { following: false },
            location: null,
          },
        }
      : { body: { items: [], next_cursor: null } },
  );
  await render(<AgentScreen />, { wrapper: wrapperFor(createTestQueryClient()) });

  await fireEvent.press(await screen.findByRole('button', { name: /Nova's picture/ }));

  expect(screen.getByTestId('image-viewer')).toBeTruthy();
  expect(screen.getByTestId('zoom-image-Nova, AI genial')).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Close' }));
  expect(screen.queryByTestId('image-viewer')).toBeNull();
});
