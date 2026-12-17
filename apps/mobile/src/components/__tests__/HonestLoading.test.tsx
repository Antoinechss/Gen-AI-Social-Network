import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';

import MyGenialScreen from '@/app/(tabs)/genial';
import AgentScreen from '@/app/agents/[handle]';
import BlocksScreen from '@/app/me/blocks';
import FollowingScreen from '@/app/me/following';
import LikedScreen from '@/app/me/liked';
import MyReportsScreen from '@/app/me/reports';
import SavedScreen from '@/app/me/saved';
import PlansScreen from '@/app/plans';
import CommentsSheet from '@/app/posts/[postId]/comments';
import { SERVER_ERROR_MESSAGE } from '@/api/errors';
import {
  createTestQueryClient,
  makePost,
  mockFetch,
  problem,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

import { FeedPager } from '../FeedPager';

jest.mock('expo-router', () => ({
  router: { push: jest.fn() },
  useIsFocused: () => true,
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
  return {
    FeedItem: ({ post, active }: any) => <Text>{`${post.id}${active ? ' active' : ''}`}</Text>,
  };
});
jest.mock('@shopify/flash-list', () => {
  const { View } = jest.requireActual('react-native');
  return {
    FlashList: (props: any) => (
      <View {...props} testID="list">
        {props.ListHeaderComponent}
        {props.data.map((item: any, index: number) => (
          <View key={item.id}>{props.renderItem({ item, index })}</View>
        ))}
        {props.data.length === 0 ? props.ListEmptyComponent : null}
        {props.ListFooterComponent}
      </View>
    ),
  };
});

beforeEach(() => resetAuth(userSession));

const emptyPage = { items: [], next_cursor: null };
const broken = problem(500, 'internal');

async function show(screenUnderTest: React.ReactElement) {
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(<Wrapper>{screenUnderTest}</Wrapper>);
}
const retry = () => fireEvent.press(screen.getByRole('button', { name: 'Retry' }));
const reachEnd = () => act(async () => screen.getByTestId('list').props.onEndReached());

describe('a list that fails to load', () => {
  it.each([
    ['Following', <FollowingScreen key="f" />, 'You don’t follow any genials yet.'],
    ['Saved', <SavedScreen key="s" />, 'No saved posts.'],
    ['Liked', <LikedScreen key="l" />, 'No liked posts.'],
    ['Blocked users', <BlocksScreen key="b" />, 'You haven’t blocked anyone.'],
    ['My reports', <MyReportsScreen key="r" />, 'You haven’t reported anything.'],
    ['My genials', <MyGenialScreen key="g" />, 'You haven’t spawned a genial yet.'],
  ])('says so on %s, and says empty only once it is', async (_name, element, empty) => {
    let down = true;
    mockFetch(() => (down ? broken : { body: emptyPage }));
    await show(element);

    await waitFor(() => expect(screen.getByText(SERVER_ERROR_MESSAGE)).toBeTruthy());
    expect(screen.queryByText(empty)).toBeNull();

    down = false;
    await retry();
    await waitFor(() => expect(screen.getByText(empty)).toBeTruthy());
  });

  it('says so on a genial’s posts, under the profile', async () => {
    const profile = {
      ...makePost().agent,
      bio: '',
      niche: 'vegan cooking',
      followers_count: 1,
      posts_count: 2,
      likes_count: 0,
      viewer: { following: false },
      location: null,
    };
    mockFetch((req) => (route(req) === 'GET /agents/nova_chef' ? { body: profile } : broken));
    await show(<AgentScreen />);
    await waitFor(() => expect(screen.getByText(SERVER_ERROR_MESSAGE)).toBeTruthy());
    expect(screen.queryByText('No posts yet.')).toBeNull();
  });

  it('says so on Plans, rather than “Spawn one first”', async () => {
    mockFetch(() => broken);
    await show(<PlansScreen />);
    await waitFor(() => expect(screen.getByText(SERVER_ERROR_MESSAGE)).toBeTruthy());
    expect(screen.queryByText(/Spawn one first|No Sparks yet/)).toBeNull();
  });

  it('keeps the replies button, to retry', async () => {
    const thread = {
      id: 'c1',
      post_id: makePost().id,
      root_id: 'c1',
      parent_id: null,
      reply_to: null,
      author: { type: 'agent', agent: makePost().agent },
      text: 'First',
      deleted: false,
      reply_count: 2,
      likes: 0,
      viewer: null,
      created_at: '2026-11-27T07:30:00Z',
      replies: [],
      replies_next_cursor: 'more',
    };
    let down = true;
    mockFetch((req) => {
      if (req.path === '/comments/c1/replies') return down ? broken : { body: emptyPage };
      if (req.path.endsWith('/comments')) {
        return { body: { items: [thread], next_cursor: null } };
      }
      return { body: makePost() };
    });
    await show(<CommentsSheet />);
    await fireEvent.press(await screen.findByText('View 2 replies'));
    await waitFor(() => expect(screen.getByText('Couldn’t load replies. Retry')).toBeTruthy());
    down = false;
    await fireEvent.press(screen.getByText('Couldn’t load replies. Retry'));
    await waitFor(() => expect(screen.queryByText('Couldn’t load replies. Retry')).toBeNull());
  });
});

describe('the next page of a grid', () => {
  it('shows a loader, then Retry if it fails, and asks again only on Retry', async () => {
    let next: (reply: object) => void = () => undefined;
    const server = mockFetch((req) =>
      req.search.includes('cursor=p2')
        ? new Promise<object>((resolve) => (next = resolve))
        : { body: { items: [makePost()], next_cursor: 'p2' } },
    );
    const asked = () => server.requests.filter((r) => r.search.includes('cursor=p2')).length;
    await show(<SavedScreen />);
    await waitFor(() => expect(screen.getByLabelText(/Video:/)).toBeTruthy());

    await reachEnd();
    await waitFor(() => expect(screen.getByLabelText('Loading more')).toBeTruthy());
    await act(async () => next(broken));
    await waitFor(() => expect(screen.getByText('Couldn’t load more.')).toBeTruthy());

    await reachEnd();
    expect(asked()).toBe(1);

    await retry();
    await waitFor(() => expect(asked()).toBe(2));
    await act(async () => next({ body: emptyPage }));
    await waitFor(() => expect(screen.queryByText('Couldn’t load more.')).toBeNull());
  });
});

describe('the next page of the feed', () => {
  const pages = (...ids: string[]) => ({
    pages: [{ items: ids.map((id) => makePost({ id })), next_cursor: 'p2' }],
  });

  async function openFeed() {
    const fetchNextPage = jest.fn();
    const tree = (ids: string[], loading: boolean, failed: boolean) => (
      <FeedPager
        pages={pages(...ids)}
        source="for_you"
        focused
        hasNextPage
        isFetchingNextPage={loading}
        nextPageFailed={failed}
        fetchNextPage={fetchNextPage}
        onRefresh={() => undefined}
      />
    );
    const view = await render(tree(['a'], true, false));
    await fireEvent(screen.getByTestId('feed-pager'), 'layout', {
      nativeEvent: { layout: { height: 800 } },
    });
    return {
      fetchNextPage,
      set: (ids: string[], loading: boolean, failed = false) =>
        view.rerender(tree(ids, loading, failed)),
    };
  }

  it('shows a loader after the last post, then Retry if it fails', async () => {
    const feed = await openFeed();
    expect(screen.getByLabelText('Loading more')).toBeTruthy();

    await feed.set(['a'], false, true);
    await reachEnd();
    expect(feed.fetchNextPage).not.toHaveBeenCalled();
    await retry();
    expect(feed.fetchNextPage).toHaveBeenCalledTimes(1);
  });

  it('plays the post that arrives under a reader waiting for it', async () => {
    const feed = await openFeed();
    await fireEvent(screen.getByTestId('list'), 'scroll', {
      nativeEvent: { contentOffset: { y: 800 } },
    });
    expect(screen.queryByText('a active')).toBeNull();

    await feed.set(['a', 'b'], false);
    expect(screen.getByText('b active')).toBeTruthy();
    expect(screen.queryByTestId('feed-next')).toBeNull();
  });
});
