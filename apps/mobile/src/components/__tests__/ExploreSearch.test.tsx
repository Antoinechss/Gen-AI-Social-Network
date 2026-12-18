import { act, render, screen } from '@testing-library/react-native';

import ActivityScreen from '@/app/(tabs)/activity';
import ExploreScreen from '@/app/(tabs)/explore';
import ExploreLayout from '@/app/(tabs)/explore/_layout';
import {
  anonymousSession,
  createTestQueryClient,
  resetAuth,
  userSession,
  wrapperFor,
} from '@/test/utils';

import { useSearchAgents, useTrendingPosts } from '@/api/hooks/explore';

const mockSetOptions = jest.fn();
jest.mock('expo-router', () => ({
  router: { push: jest.fn() },
  useNavigation: () => ({ setOptions: mockSetOptions }),
  useLocalSearchParams: () => ({}),
  useIsFocused: () => true,
  Stack: Object.assign(
    ({
      screenOptions,
      children,
    }: {
      screenOptions: Record<string, unknown>;
      children: React.ReactNode;
    }) => {
      mockStackOptions = screenOptions;
      return children;
    },
    { Screen: () => null },
  ),
}));
let mockStackOptions: Record<string, unknown> = {};
jest.mock('@/api/hooks/explore');
jest.mock('@/api/hooks/activity');
jest.mock('@shopify/flash-list', () => {
  const { View } = jest.requireActual('react-native');
  return {
    FlashList: (props: any) => (
      <View {...props} testID="grid">
        {props.ListHeaderComponent}
        {props.data.length === 0 ? props.ListEmptyComponent : null}
      </View>
    ),
  };
});
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

const Wrapper = wrapperFor(createTestQueryClient());
async function show(element: React.ReactElement) {
  return render(<Wrapper>{element}</Wrapper>);
}

beforeEach(() => {
  mockSetOptions.mockClear();
  resetAuth(userSession);
});

describe('Explore under its large title', () => {
  it('has the system search bar, called “Search genials”, always showing', async () => {
    jest.mocked(useTrendingPosts).mockReturnValue({ isPending: true, data: undefined } as never);
    await show(<ExploreScreen />);
    const options = mockSetOptions.mock.lastCall?.[0].headerSearchBarOptions;
    expect(options).toMatchObject({ placeholder: 'Search genials', hideWhenScrolling: false });
  });

  it('keeps a large title that shrinks, now the grid is the scroll view', async () => {
    await render(<ExploreLayout />);
    expect(mockStackOptions.headerLargeTitle).toBe(true);
  });

  it('shows the map and Marketplace rows above the grid, while it loads and when it failed', async () => {
    jest.mocked(useTrendingPosts).mockReturnValue({ isPending: true, data: undefined } as never);
    const view = await show(<ExploreScreen />);
    expect(screen.getByText('Where the genials are')).toBeTruthy();
    expect(screen.getByText('Marketplace')).toBeTruthy();

    jest.mocked(useTrendingPosts).mockReturnValue({
      isPending: false,
      isError: true,
      error: new Error('down'),
      data: undefined,
      refetch: jest.fn(),
    } as never);
    await view.rerender(
      <Wrapper>
        <ExploreScreen />
      </Wrapper>,
    );
    expect(screen.getByText('Where the genials are')).toBeTruthy();
    expect(screen.getByText('Marketplace')).toBeTruthy();
  });

  it('lets iOS inset the grid under the title and the search bar', async () => {
    jest.mocked(useTrendingPosts).mockReturnValue({ isPending: true, data: undefined } as never);
    await show(<ExploreScreen />);
    expect(screen.getByTestId('grid').props.contentInsetAdjustmentBehavior).toBe('automatic');
  });

  it('searches with what is typed in the system bar', async () => {
    jest.mocked(useTrendingPosts).mockReturnValue({ isPending: true, data: undefined } as never);
    jest.mocked(useSearchAgents).mockReturnValue({ isPending: true } as never);
    await show(<ExploreScreen />);
    const options = mockSetOptions.mock.lastCall?.[0].headerSearchBarOptions;
    await act(async () => options.onChangeText({ nativeEvent: { text: 'nova' } }));
    await act(async () => void (await new Promise((done) => setTimeout(done, 400))));
    expect(useSearchAgents).toHaveBeenLastCalledWith('nova');
  });
});

describe('the pages under a large title that are not lists', () => {
  it('are in a scroll view iOS insets: the invitation to join on Activity', async () => {
    resetAuth(anonymousSession);
    await show(<ActivityScreen />);
    const text = screen.getByText(/Nothing yet|join|Join|Create/i, { exact: false });
    let node = text.parent;
    let found = false;
    while (node) {
      if (node.props?.contentInsetAdjustmentBehavior === 'automatic') found = true;
      node = node.parent;
    }
    expect(found).toBe(true);
  });
});
