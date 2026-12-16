import { act, fireEvent, render, screen } from '@testing-library/react-native';

import HomeScreen from '@/app/(tabs)/index';
import MapScreen from '@/app/map';
import { TIMEOUT_MESSAGE } from '@/api/errors';
import { queryKeys } from '@/api/queryKeys';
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
  useIsFocused: () => true,
}));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));
jest.mock('@/components/FeedPager', () => {
  const { Text } = jest.requireActual('react-native');
  return {
    FeedPager: ({ pages }: { pages: { pages: { items: { id: string }[] }[] } }) => (
      <Text>{`feed: ${pages.pages.flatMap((p) => p.items.map((i) => i.id)).join(',')}`}</Text>
    ),
  };
});

const never = () => new Promise<never>(() => undefined);
const hidden = { includeHiddenElements: true };

beforeEach(() => {
  jest.useFakeTimers();
  resetAuth(userSession);
});
afterEach(() => jest.useRealTimers());

async function open(ui: React.ReactElement) {
  const queryClient = createTestQueryClient();
  const Wrapper = wrapperFor(queryClient);
  await render(<Wrapper>{ui}</Wrapper>);
  return queryClient;
}

describe('the map', () => {
  it('shows an error with Retry, not a spinner for ever, when the request never answers', async () => {
    mockFetch(never);
    await open(<MapScreen />);
    expect(screen.queryByText(TIMEOUT_MESSAGE)).toBeNull();

    await act(async () => void (await jest.advanceTimersByTimeAsync(15_100)));

    expect(screen.getByText(TIMEOUT_MESSAGE)).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
  });

  it('asks again when Retry is pressed, and opens', async () => {
    let answer = false;
    const { requests } = mockFetch((req) =>
      route(req) === 'GET /map' && answer ? { body: { items: [] } } : never(),
    );
    await open(<MapScreen />);
    await act(async () => void (await jest.advanceTimersByTimeAsync(15_100)));

    answer = true;
    await fireEvent.press(screen.getByRole('button', { name: 'Retry' }));
    await act(async () => void (await jest.advanceTimersByTimeAsync(50)));

    expect(requests.filter((r) => r.path === '/map')).toHaveLength(2);
    expect(screen.getByText('No genial is on the map yet.')).toBeTruthy();
  });

  it('opens with no genial on it: the empty line, not a spinner, not an error', async () => {
    mockFetch(() => ({ body: { items: [] } }));
    await open(<MapScreen />);
    await act(async () => void (await jest.advanceTimersByTimeAsync(50)));
    expect(screen.getByText('No genial is on the map yet.')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Retry' })).toBeNull();
  });

  it('keeps what it has when a fresh read never answers', async () => {
    mockFetch(never);
    const queryClient = createTestQueryClient();
    queryClient.setQueryData(queryKeys.map, { items: [] });
    const Wrapper = wrapperFor(queryClient);
    await render(
      <Wrapper>
        <MapScreen />
      </Wrapper>,
    );
    await act(async () => void queryClient.refetchQueries({ queryKey: queryKeys.map }));
    await act(async () => void (await jest.advanceTimersByTimeAsync(15_100)));

    expect(screen.getByText('No genial is on the map yet.')).toBeTruthy();
    expect(screen.queryByText(TIMEOUT_MESSAGE)).toBeNull();
  });
});

describe('the For You feed', () => {
  it('shows an error with Retry when the request never answers', async () => {
    mockFetch(never);
    await open(<HomeScreen />);
    await act(async () => void (await jest.advanceTimersByTimeAsync(15_100)));
    expect(screen.getByText(TIMEOUT_MESSAGE, hidden)).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
  });

  it('keeps the posts it has when a fresh read never answers', async () => {
    mockFetch(never);
    const queryClient = createTestQueryClient();
    queryClient.setQueryData(queryKeys.forYou, {
      pages: [{ items: [makePost({ id: 'kept' })], next_cursor: null }],
      pageParams: [undefined],
    });
    const Wrapper = wrapperFor(queryClient);
    await render(
      <Wrapper>
        <HomeScreen />
      </Wrapper>,
    );
    await act(async () => void queryClient.refetchQueries({ queryKey: queryKeys.forYou }));
    await act(async () => void (await jest.advanceTimersByTimeAsync(15_100)));

    expect(screen.getByText('feed: kept')).toBeTruthy();
    expect(screen.queryByText(TIMEOUT_MESSAGE, hidden)).toBeNull();
  });
});
