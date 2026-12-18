import { act, fireEvent, render, screen } from '@testing-library/react-native';

import ExploreScreen from '@/app/(tabs)/explore';
import HomeScreen from '@/app/(tabs)/index';
import { useSearchAgents, useTrendingPosts } from '@/api/hooks/explore';
import { useFollowingFeed, useForYouFeed } from '@/api/hooks/feed';
import { writeFeedCache } from '@/lib/feedCache';
import { selectIdentity, useAuthStore } from '@/auth/store';
import { makePost, resetAuth, userSession } from '@/test/utils';

const mounts: string[] = [];
const mockSetOptions = jest.fn();
jest.mock('expo-router', () => ({
  router: { push: jest.fn() },
  useNavigation: () => ({ setOptions: mockSetOptions }),
  useIsFocused: () => true,
  useLocalSearchParams: () => ({}),
}));
jest.mock('@/api/hooks/feed');
jest.mock('@/api/hooks/explore');
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));
jest.mock('@/components/FeedPager', () => {
  const { useEffect: effect } = jest.requireActual('react');
  const { Pressable: Press, Text: Label } = jest.requireActual('react-native');
  return {
    FeedPager: ({
      pages,
      source,
      onMoved,
    }: {
      pages: { pages: { items: { id: string }[] }[] };
      source: string;
      onMoved?: () => void;
    }) => {
      effect(() => {
        mounts.push(source);
      }, [source]);
      return (
        <Press accessibilityLabel={`scroll ${source}`} onPress={onMoved}>
          <Label>{`${source}: ${pages.pages.flatMap((p) => p.items.map((i) => i.id)).join(',')}`}</Label>
        </Press>
      );
    },
  };
});
jest.mock('@/components/PostGrid', () => {
  const { useEffect: effect } = jest.requireActual('react');
  const { Text: Label } = jest.requireActual('react-native');
  return {
    PostGrid: () => {
      effect(() => {
        mounts.push('grid');
      }, []);
      return <Label>the grid</Label>;
    },
  };
});

const page = (...ids: string[]) => ({
  items: ids.map((id) => makePost({ id })),
  next_cursor: null,
});
const feed = (...ids: string[]) =>
  ({
    isPending: false,
    isError: false,
    isFetching: false,
    isRefetching: false,
    hasNextPage: false,
    isFetchingNextPage: false,
    fetchNextPage: jest.fn(),
    refetch: jest.fn(),
    data: { pages: [page(...ids)], pageParams: [undefined] },
  }) as never;
const pending = { isPending: true, isError: false, isFetching: true, isRefetching: false } as never;

beforeEach(() => {
  mounts.length = 0;
  resetAuth(userSession);
});

describe('Home keeps each feed where it was left', () => {
  it('makes Following when it is first opened, and never remakes either', async () => {
    jest.mocked(useForYouFeed).mockReturnValue(feed('a', 'b'));
    jest.mocked(useFollowingFeed).mockReturnValue(feed('f1'));
    await render(<HomeScreen />);
    expect(mounts).toEqual(['for_you']);

    await fireEvent.press(screen.getByRole('tab', { name: 'Following' }));
    await fireEvent.press(screen.getByRole('tab', { name: 'For You' }));
    await fireEvent.press(screen.getByRole('tab', { name: 'Following' }));

    expect(mounts).toEqual(['for_you', 'following']);
  });

  it('hides the feed that is not shown from touches and screen readers', async () => {
    jest.mocked(useForYouFeed).mockReturnValue(feed('a'));
    jest.mocked(useFollowingFeed).mockReturnValue(feed('f1'));
    await render(<HomeScreen />);
    await fireEvent.press(screen.getByRole('tab', { name: 'Following' }));

    expect(screen.getByText('following: f1')).toBeTruthy();
    expect(screen.queryByText('for_you: a')).toBeNull(); // hidden from screen readers
    expect(screen.getByText('for_you: a', { includeHiddenElements: true })).toBeTruthy();
  });
});

describe('the saved posts and the real feed', () => {
  async function openOnSaved() {
    jest.mocked(useFollowingFeed).mockReturnValue(pending);
    jest.mocked(useForYouFeed).mockReturnValue(pending);
    const identity = selectIdentity(useAuthStore.getState()) as string;
    await writeFeedCache(identity, page('old1', 'old2'));
    const view = await render(<HomeScreen />);
    await screen.findByText('for_you: old1,old2');
    return view;
  }

  it('replaces them when the reader has not moved', async () => {
    const view = await openOnSaved();
    jest.mocked(useForYouFeed).mockReturnValue(feed('new1', 'new2'));
    await view.rerender(<HomeScreen />);
    expect(screen.getByText('for_you: new1,new2')).toBeTruthy();
  });

  it('puts the real feed after them when the reader had moved on', async () => {
    const view = await openOnSaved();
    await act(async () => void fireEvent.press(screen.getByLabelText('scroll for_you')));
    jest.mocked(useForYouFeed).mockReturnValue(feed('new1', 'old2'));
    await view.rerender(<HomeScreen />);
    // The pager drops the post that is in both.
    expect(screen.getByText('for_you: old1,old2,new1,old2')).toBeTruthy();
  });
});

/** Types in the system's search bar, which the screen put in its header options. */
async function typeInSearch(text: string) {
  const options = mockSetOptions.mock.lastCall?.[0];
  await act(async () => options.headerSearchBarOptions.onChangeText({ nativeEvent: { text } }));
}

describe('Explore keeps its grid behind a search', () => {
  it('does not make the grid again when the search is cleared', async () => {
    jest.mocked(useTrendingPosts).mockReturnValue(feed('t1') as never);
    jest.mocked(useSearchAgents).mockReturnValue({
      isPending: false,
      isError: false,
      data: { pages: [{ items: [], next_cursor: null }], pageParams: [undefined] },
      hasNextPage: false,
      isFetchingNextPage: false,
    } as never);
    await render(<ExploreScreen />);
    expect(mounts).toEqual(['grid']);

    await typeInSearch('nova');
    await act(async () => void (await new Promise((done) => setTimeout(done, 400))));
    expect(screen.getByText('the grid', { includeHiddenElements: true })).toBeTruthy();

    await typeInSearch('');
    await act(async () => void (await new Promise((done) => setTimeout(done, 400))));
    expect(screen.getByText('the grid')).toBeTruthy();
    expect(mounts).toEqual(['grid']);
  });
});
