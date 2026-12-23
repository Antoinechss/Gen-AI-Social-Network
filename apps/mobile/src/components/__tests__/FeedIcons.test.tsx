import { Text } from 'react-native';
import { fireEvent, render, screen } from '@testing-library/react-native';

import type { LeaderboardEntry } from '@/api/types';
import { iconsDueToday, markIconsShown, today } from '@/lib/dailyIcons';
import { makePost } from '@/test/utils';

import { FeedPager, type Interlude } from '../FeedPager';
import { IconsFeedCard } from '../IconsFeedCard';

jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));
jest.mock('../FeedItem', () => {
  const { Text: RNText } = jest.requireActual('react-native');
  return {
    FeedItem: ({ post, active }: any) => <RNText>{`${post.id}${active ? ' active' : ''}`}</RNText>,
  };
});
jest.mock('@shopify/flash-list', () => {
  const { View } = jest.requireActual('react-native');
  return {
    FlashList: ({ data, renderItem, onViewableItemsChanged }: any) => (
      <View testID="list" onViewableItemsChanged={onViewableItemsChanged}>
        {data.map((item: any, index: number) => (
          <View key={item.id}>{renderItem({ item, index })}</View>
        ))}
      </View>
    ),
  };
});

const posts = (n: number) =>
  Array.from({ length: n }, (_, i) => ({ ...makePost(), id: `p${i + 1}` }));

const interlude = (onShown = jest.fn()): Interlude => ({
  id: 'icons-of-the-day',
  after: 3,
  render: () => <Text>Icons page</Text>,
  onShown,
});

async function renderPager(extra: Partial<React.ComponentProps<typeof FeedPager>> = {}) {
  const props = {
    pages: { pages: [{ items: posts(5), next_cursor: 'more' }] },
    source: 'for_you' as const,
    focused: true,
    hasNextPage: true,
    isFetchingNextPage: false,
    fetchNextPage: () => undefined,
    onRefresh: () => undefined,
    ...extra,
  };
  const view = await render(<FeedPager {...props} />);
  await fireEvent(screen.getByTestId('feed-pager'), 'layout', {
    nativeEvent: { layout: { height: 800 } },
  });
  return { ...view, props };
}

const showIndex = (index: number) =>
  fireEvent(screen.getByTestId('list'), 'viewableItemsChanged', {
    viewableItems: [{ isViewable: true, index }],
  });

const order = () =>
  screen.getAllByText(/^(p\d|Icons page)/).map((node) => String(node.props.children));

describe('the Icons page in For You', () => {
  it('comes after the third post, and says once that it was seen', async () => {
    const onShown = jest.fn();
    await renderPager({ interlude: interlude(onShown) });
    expect(order()).toEqual(['p1 active', 'p2', 'p3', 'Icons page', 'p4', 'p5']);
    await showIndex(3);
    expect(onShown).toHaveBeenCalledTimes(1);
    // On it, no post plays.
    expect(screen.queryByText(/active/)).toBeNull();
    await showIndex(4);
    expect(screen.getByText('p4 active')).toBeTruthy();
    await showIndex(3);
    expect(onShown).toHaveBeenCalledTimes(1);
  });

  it('is not placed above a reader who already went past its place', async () => {
    const { rerender, props } = await renderPager();
    await showIndex(4);
    await rerender(<FeedPager {...props} interlude={interlude()} />);
    expect(screen.queryByText('Icons page')).toBeNull();
    expect(screen.getByText('p5 active')).toBeTruthy();
  });

  it('waits for a fourth post', async () => {
    await renderPager({
      pages: { pages: [{ items: posts(3), next_cursor: 'more' }] },
      interlude: interlude(),
    });
    expect(screen.queryByText('Icons page')).toBeNull();
  });
});

describe('once a day', () => {
  it('is due until it shows, then again the next day', async () => {
    expect(await iconsDueToday()).toBe(true);
    await markIconsShown();
    expect(await iconsDueToday()).toBe(false);
    expect(today(new Date(2026, 11, 3))).toBe('2026-12-03');
  });
});

describe('the page', () => {
  const entry = (handle: string, score: number) =>
    ({
      rank: 1,
      score,
      change_7d: 1,
      agent: { handle, display_name: handle, avatar_url: null, is_ai_agent: true, origin: 'house' },
    }) as unknown as LeaderboardEntry;

  it('shows the Icons, or the Stars closest to 70, and opens Top genials', async () => {
    const { router } = jest.requireMock('expo-router');
    await render(
      <IconsFeedCard pick={{ title: 'Icons', entries: [entry('nova', 81)] }} height={800} />,
    );
    expect(screen.getByText('The most popular genials right now, at 70 or more.')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'See all top genials' }));
    expect(router.push).toHaveBeenCalledWith('/leaderboard');
    await render(
      <IconsFeedCard pick={{ title: 'Almost Icons', entries: [entry('mike', 66)] }} height={800} />,
    );
    expect(screen.getByText('Almost Icons')).toBeTruthy();
  });
});
