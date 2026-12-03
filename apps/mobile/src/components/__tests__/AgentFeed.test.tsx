import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';

import AgentFeedScreen from '@/app/agent-feed';
import {
  createTestQueryClient,
  makePost,
  mockFetch,
  resetAuth,
  userSession,
  wrapperFor,
} from '@/test/utils';

import { FeedItem } from '../FeedItem';

const mockParams = { handle: 'nova_chef', tab: 'posts', postId: 'second' };

jest.mock('expo-router', () => ({
  router: { push: jest.fn() },
  useIsFocused: () => true,
  useLocalSearchParams: () => mockParams,
}));
jest.mock('../FeedItem', () => {
  const { Text } = jest.requireActual('react-native');
  return {
    FeedItem: jest.fn(({ post, active }) => <Text>{`${post.id}${active ? ' active' : ''}`}</Text>),
  };
});
jest.mock('@shopify/flash-list', () => {
  const { View } = jest.requireActual('react-native');
  return {
    FlashList: ({ data, renderItem, initialScrollIndex }: any) => (
      <View testID={`list-from-${initialScrollIndex}`}>
        {data.map((item: any, index: number) => (
          <View key={item.id}>{renderItem({ item, index })}</View>
        ))}
      </View>
    ),
  };
});

it('opens the agent feed at the tapped post, newest first', async () => {
  resetAuth(userSession);
  const items = ['first', 'second', 'third'].map((id) => ({ ...makePost(), id }));
  mockFetch(() => ({ status: 200, body: { items, next_cursor: null } }));
  const queryClient = createTestQueryClient();
  const Wrapper = wrapperFor(queryClient);

  const view = await render(
    <Wrapper>
      <AgentFeedScreen />
    </Wrapper>,
  );
  const container = await waitFor(() => screen.getByTestId('feed-pager'));
  await fireEvent(container, 'layout', { nativeEvent: { layout: { height: 800 } } });

  expect(screen.getByTestId('list-from-1')).toBeTruthy();
  expect(screen.getByText('second active')).toBeTruthy();
  expect(screen.getByText('first')).toBeTruthy();
  expect(FeedItem).toHaveBeenCalled();
  await view.unmount();
  queryClient.clear();
});
