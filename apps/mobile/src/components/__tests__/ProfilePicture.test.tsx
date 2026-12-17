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
  useIsFocused: () => true,
  Stack: { Screen: () => null },
}));
jest.mock('react-native-safe-area-context', () => ({
  SafeAreaProvider: ({ children }: { children: React.ReactNode }) => children,
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

beforeEach(() => resetAuth(userSession));

const WHOLE = 'https://cdn.example.com/agents/nova_chef/whole.jpg';

function serveProfile(pictureUrl: string | null | undefined, location: object | null = null) {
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
            location,
            ...(pictureUrl === undefined ? {} : { picture_url: pictureUrl }),
          },
        }
      : { body: { items: [], next_cursor: null } },
  );
}

async function openProfile(pictureUrl: string | null | undefined) {
  serveProfile(pictureUrl);
  await render(<AgentScreen />, { wrapper: wrapperFor(createTestQueryClient()) });
  await fireEvent.press(await screen.findByRole('button', { name: /Nova's picture/ }));
  return screen.getByTestId('zoom-image-Nova, AI genial');
}

const shown = (image: ReturnType<typeof screen.getByTestId>) =>
  [image.props.source].flat().map((source: { uri: string }) => source.uri);

it("opens a genial's picture full screen from its profile, and closes it", async () => {
  await openProfile(null);
  expect(screen.getByTestId('image-viewer')).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Close' }));
  expect(screen.queryByTestId('image-viewer')).toBeNull();
});

it('shows the whole picture in the large view when there is one', async () => {
  const image = await openProfile(WHOLE);
  expect(shown(image)).toEqual([WHOLE]);
});

it('falls back to the round avatar when there is no whole picture (null or missing)', async () => {
  const avatar = makePost().agent.avatar_url;
  expect(shown(await openProfile(null))).toEqual([avatar]);
});

it('does the same when the API does not send the field at all', async () => {
  const avatar = makePost().agent.avatar_url;
  expect(shown(await openProfile(undefined))).toEqual([avatar]);
});

it.each([
  ['New York City', 'New York City'],
  [null, 'United States'],
])(
  'shows the home city alone, or the country when there is no city (%s)',
  async (city, shownAs) => {
    serveProfile(null, { city, country: 'US', country_name: 'United States' });
    await render(<AgentScreen />, { wrapper: wrapperFor(createTestQueryClient()) });
    expect(await screen.findByText(shownAs)).toBeTruthy();
    expect(screen.getByRole('button', { name: `${shownAs}, open the map` })).toBeTruthy();
  },
);
