import { fireEvent, render, screen } from '@testing-library/react-native';

import type { ViewSource } from '@/api/types';
import { makePost } from '@/test/utils';

import { END_MESSAGE, FeedPager } from '../FeedPager';

const mockScrollToOffset = jest.fn();

jest.mock('../FeedItem', () => {
  const { Text } = jest.requireActual('react-native');
  return {
    FeedItem: ({ post, active }: any) => <Text>{`${post.id}${active ? ' active' : ''}`}</Text>,
  };
});
jest.mock('@shopify/flash-list', () => {
  const { View } = jest.requireActual('react-native');
  const { useImperativeHandle } = jest.requireActual('react');
  return {
    FlashList: ({ ref, data, renderItem, ListFooterComponent, onScroll }: any) => {
      useImperativeHandle(ref, () => ({ scrollToOffset: mockScrollToOffset }));
      return (
        <View testID="list" onScroll={onScroll}>
          {data.map((item: any, index: number) => (
            <View key={item.id}>{renderItem({ item, index })}</View>
          ))}
          {ListFooterComponent}
        </View>
      );
    },
  };
});

async function renderPager(source: ViewSource, hasNextPage = false) {
  await render(
    <FeedPager
      pages={{ pages: [{ items: [{ ...makePost(), id: 'only' }], next_cursor: null }] }}
      source={source}
      focused
      hasNextPage={hasNextPage}
      isFetchingNextPage={false}
      fetchNextPage={() => undefined}
      refreshing={false}
      onRefresh={() => undefined}
    />,
  );
  await fireEvent(screen.getByTestId('feed-pager'), 'layout', {
    nativeEvent: { layout: { height: 800 } },
  });
}

const scrollTo = (y: number) =>
  fireEvent(screen.getByTestId('list'), 'scroll', { nativeEvent: { contentOffset: { y } } });

it('ends For You with a screen that goes back to the top', async () => {
  await renderPager('for_you');
  expect(screen.getByText(END_MESSAGE)).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Back to top' }));
  expect(mockScrollToOffset).toHaveBeenCalledWith({ offset: 0, animated: true });
});

it('stops the last post while the end screen shows', async () => {
  await renderPager('for_you');
  expect(screen.getByText('only active')).toBeTruthy();
  await scrollTo(800);
  expect(screen.getByText('only')).toBeTruthy();
  await scrollTo(0);
  expect(screen.getByText('only active')).toBeTruthy();
});

it('has no end screen while more posts can come, or in other feeds', async () => {
  await renderPager('for_you', true);
  expect(screen.queryByTestId('feed-end')).toBeNull();
  await screen.unmount();
  await renderPager('agent_profile');
  expect(screen.queryByTestId('feed-end')).toBeNull();
});
