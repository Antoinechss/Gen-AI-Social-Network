import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { AppState, type AppStateStatus } from 'react-native';

import ActivityScreen from '@/app/(tabs)/activity';
import ExploreScreen from '@/app/(tabs)/explore';
import MyGenialScreen from '@/app/(tabs)/genial';
import AgentScreen from '@/app/agents/[handle]';
import CommentsSheet from '@/app/posts/[postId]/comments';
import { AWAY_MS } from '@/lib/useOnReturn';
import {
  createTestQueryClient,
  makePost,
  mockFetch,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

import { FeedPager } from '../FeedPager';

let mockFocused = true;
const mockSetOptions = jest.fn();
jest.mock('expo-router', () => ({
  router: { push: jest.fn() },
  useNavigation: () => ({ setOptions: mockSetOptions }),
  useIsFocused: () => mockFocused,
  useLocalSearchParams: () => ({
    handle: 'nova_chef',
    postId: '0f1e2d3c-4b5a-4968-8776-655443322110',
  }),
}));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));
jest.mock('../FeedItem', () => {
  const { Text } = jest.requireActual('react-native');
  return { FeedItem: ({ post }: any) => <Text>{post.id}</Text> };
});
// The list, reduced to what these tests drive; each new one is counted.
let mockLists = 0;
jest.mock('@shopify/flash-list', () => {
  const { View } = jest.requireActual('react-native');
  const { useEffect } = jest.requireActual('react');
  return {
    FlashList: (props: any) => {
      useEffect(() => void (mockLists += 1), []);
      return (
        <View {...props} testID="list">
          {props.ListHeaderComponent}
          {props.data.map((item: any, index: number) => (
            <View key={item.id}>{props.renderItem({ item, index })}</View>
          ))}
          {props.data.length === 0 ? props.ListEmptyComponent : null}
        </View>
      );
    },
  };
});

const listeners = new Set<(state: AppStateStatus) => void>();
let now = 0;

beforeEach(() => {
  mockFocused = true;
  mockLists = 0;
  listeners.clear();
  now = 1_000_000;
  jest.spyOn(Date, 'now').mockImplementation(() => now);
  jest.spyOn(AppState, 'addEventListener').mockImplementation((_type, listener) => {
    listeners.add(listener);
    return { remove: () => void listeners.delete(listener) };
  });
  resetAuth(userSession);
});
afterEach(() => jest.restoreAllMocks());

const go = (state: AppStateStatus) => act(async () => listeners.forEach((l) => l(state)));
async function away(ms: number) {
  await go('background');
  now += ms;
  await go('active');
}
const Wrapper = () => wrapperFor(createTestQueryClient());
const emptyPage = { items: [], next_cursor: null };
const reads = (server: ReturnType<typeof mockFetch>, path: string) =>
  server.requests.filter((req) => req.path === path).length;
const pull = (testID = 'list') =>
  act(async () => void screen.getByTestId(testID).props.onRefresh?.());

describe('coming back to the app', () => {
  it('reads Activity again after more than a minute, with no spinner', async () => {
    const server = mockFetch(() => ({ body: emptyPage }));
    const Wrap = Wrapper();
    await render(
      <Wrap>
        <ActivityScreen />
      </Wrap>,
    );
    await waitFor(() => expect(screen.getByText(/Nothing yet/)).toBeTruthy());

    await away(AWAY_MS - 1);
    // A glance at Control Centre, however long, is not being away.
    await go('inactive');
    now += AWAY_MS * 5;
    await go('active');
    expect(reads(server, '/me/activity')).toBe(1);

    await away(AWAY_MS + 1);
    await waitFor(() => expect(reads(server, '/me/activity')).toBe(2));
  });

  it('reads the open comments again', async () => {
    const server = mockFetch((req) =>
      route(req).endsWith('/comments') ? { body: emptyPage } : { body: makePost() },
    );
    const Wrap = Wrapper();
    await render(
      <Wrap>
        <CommentsSheet />
      </Wrap>,
    );
    const path = `/posts/${makePost().id}/comments`;
    await waitFor(() => expect(reads(server, path)).toBe(1));
    await away(AWAY_MS + 1);
    await waitFor(() => expect(reads(server, path)).toBe(2));
  });

  const profile = {
    ...makePost().agent,
    bio: '',
    niche: 'vegan cooking',
    followers_count: 1,
    posts_count: 0,
    likes_count: 0,
    viewer: { following: false },
    location: null,
  };
  const profileServer = () =>
    mockFetch((req) =>
      route(req) === 'GET /agents/nova_chef' ? { body: profile } : { body: emptyPage },
    );

  it('reads the open profile again, once it is the screen in front', async () => {
    const server = profileServer();
    const Wrap = Wrapper();
    const tree = () => (
      <Wrap>
        <AgentScreen />
      </Wrap>
    );
    const view = await render(tree());
    await waitFor(() => expect(screen.getByText('@nova_chef')).toBeTruthy());

    // Its posts are being watched on a screen above it.
    mockFocused = false;
    await view.rerender(tree());
    await away(AWAY_MS + 1);
    expect(reads(server, '/agents/nova_chef/posts')).toBe(1);

    mockFocused = true;
    await view.rerender(tree());
    await waitFor(() => expect(reads(server, '/agents/nova_chef/posts')).toBe(2));
    expect(reads(server, '/agents/nova_chef')).toBe(2);
  });

  it('pulls to refresh a genial’s profile', async () => {
    const server = profileServer();
    const Wrap = Wrapper();
    await render(
      <Wrap>
        <AgentScreen />
      </Wrap>,
    );
    await waitFor(() => expect(screen.getByText('@nova_chef')).toBeTruthy());
    await pull();
    await waitFor(() => expect(reads(server, '/agents/nova_chef/posts')).toBe(2));
    expect(reads(server, '/agents/nova_chef')).toBe(2);
  });
});

describe('pull to refresh', () => {
  it('reads Explore’s grid again', async () => {
    const server = mockFetch(() => ({ body: emptyPage }));
    const Wrap = Wrapper();
    await render(
      <Wrap>
        <ExploreScreen />
      </Wrap>,
    );
    await waitFor(() => expect(screen.getByTestId('list')).toBeTruthy());
    await pull();
    await waitFor(() => expect(reads(server, '/explore/trending')).toBe(2));
  });

  it('reads My genials again', async () => {
    const genial = {
      handle: 'mochi_tea',
      display_name: 'Mochi',
      avatar_url: 'https://cdn.example.com/mochi.jpg',
      is_ai_agent: true,
      origin: 'spawned',
      spawned_by: null,
      location: null,
      personality: '',
      story_start: '',
      status_line: '',
      posts_count: 3,
      followers_count: 9,
      show_credit: false,
      visibility: 'public',
      intro: { status: 'approved', remakes_left: 1 },
      allowance: null,
      angles: [],
      created_at: '2026-12-12T09:00:00Z',
    };
    const server = mockFetch((req) =>
      req.path === '/me/genials' ? { body: { items: [genial], next_cursor: null } } : { body: {} },
    );
    const Wrap = Wrapper();
    await render(
      <Wrap>
        <MyGenialScreen />
      </Wrap>,
    );
    await waitFor(() => expect(screen.getByTestId('my-genial-page')).toBeTruthy());
    const before = reads(server, '/me/genials');
    await act(
      async () => void screen.getByTestId('my-genial-page').props.refreshControl.props.onRefresh(),
    );
    await waitFor(() => expect(reads(server, '/me/genials')).toBe(before + 1));
  });
});

describe('Home on coming back', () => {
  const pages = (...ids: string[]) => ({
    pages: [{ items: ids.map((id) => makePost({ id })), next_cursor: null }],
  });

  async function openFeed(refresh: () => unknown = () => undefined) {
    const onRefresh = jest.fn(refresh);
    const stop = jest.fn();
    const tree = (ids: string[]) => (
      <FeedPager
        pages={pages(...ids)}
        source="for_you"
        focused
        hasNextPage
        isFetchingNextPage={false}
        fetchNextPage={() => undefined}
        onRefresh={onRefresh}
        stopReturnRefresh={stop}
      />
    );
    const view = await render(tree(['a', 'b']));
    await fireEvent(screen.getByTestId('feed-pager'), 'layout', {
      nativeEvent: { layout: { height: 800 } },
    });
    const see = (index: number) =>
      act(async () =>
        screen.getByTestId('list').props.onViewableItemsChanged({
          viewableItems: [{ index, isViewable: true }],
        }),
      );
    const bring = (...ids: string[]) => view.rerender(tree(ids));
    return { onRefresh, stop, see, bring };
  }

  it('reads again on the first post, and starts over at the new one', async () => {
    const feed = await openFeed();
    await away(AWAY_MS + 1);
    expect(feed.onRefresh).toHaveBeenCalledTimes(1);

    await feed.bring('new', 'a', 'b');
    expect(screen.getByText('new')).toBeTruthy();
    expect(mockLists).toBe(2);
  });

  it('leaves the feed alone further down', async () => {
    const feed = await openFeed();
    await feed.see(1);
    await away(AWAY_MS + 1);
    expect(feed.onRefresh).not.toHaveBeenCalled();
    expect(mockLists).toBe(1);
  });

  it('gives the read up, and stays put, if the reader moves before it answers', async () => {
    const feed = await openFeed(() => new Promise(() => undefined));
    await away(AWAY_MS + 1);
    await act(async () => screen.getByTestId('list').props.onScrollBeginDrag());

    expect(feed.stop).toHaveBeenCalledTimes(1);
    await feed.bring('new', 'a', 'b');
    expect(mockLists).toBe(1);
  });
});
