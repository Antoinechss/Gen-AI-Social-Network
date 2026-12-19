import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';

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
import { loadRecent, rememberGenial } from '@/lib/recentSearches';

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

const livia = {
  handle: 'livia',
  display_name: 'Livia',
  niche: 'food',
  avatar_url: null,
  is_ai_agent: true,
};

function searchIs(items: unknown[]) {
  jest.mocked(useSearchAgents).mockReturnValue({
    isPending: false,
    isError: false,
    data: { pages: [{ items, next_cursor: null }], pageParams: [undefined] },
  } as never);
}

const field = () => screen.getByLabelText('Search genials');
async function type(text: string) {
  await fireEvent.changeText(field(), text);
  await act(async () => void (await new Promise((done) => setTimeout(done, 400))));
}

describe('Explore: a title and a search field that stay', () => {
  beforeEach(() => {
    jest.mocked(useTrendingPosts).mockReturnValue({ isPending: true, data: undefined } as never);
    jest.mocked(useSearchAgents).mockReturnValue({ isPending: true } as never);
  });

  it('starts at the search field: no title, no system header, nothing collapses', async () => {
    await render(<ExploreLayout />);
    expect(mockStackOptions.headerShown).toBe(false);
    await show(<ExploreScreen />);
    expect(screen.queryByRole('header', { name: 'Explore' })).toBeNull();
    expect(screen.queryByText('Explore')).toBeNull();
    expect(field().props.placeholder).toBe('Search genials');
    // Not the system's bar: nothing is put in the header.
    expect(mockSetOptions).not.toHaveBeenCalled();
  });

  it('shows the mosaic when nothing is trending', async () => {
    jest.mocked(useTrendingPosts).mockReturnValue({
      isPending: false,
      isError: false,
      data: { pages: [{ items: [] }], pageParams: [undefined] },
    } as never);
    await show(<ExploreScreen />);
    expect(screen.getByLabelText('Nothing is trending yet')).toBeTruthy();
    expect(screen.getByTestId('waiting-mosaic', { includeHiddenElements: true })).toBeTruthy();
    expect(screen.queryByText(/Nothing is trending yet/)).toBeNull();
  });

  it('shows the map and Marketplace rows above the grid, while it loads and when it failed', async () => {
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

  it('searches with what is typed', async () => {
    await show(<ExploreScreen />);
    await type('nova');
    expect(useSearchAgents).toHaveBeenLastCalledWith('nova');
  });

  it('clears what is typed with the ✕, and with Cancel when it has the keyboard', async () => {
    await show(<ExploreScreen />);
    await type('nova');
    await fireEvent.press(screen.getByRole('button', { name: 'Clear search' }));
    expect(field().props.value).toBe('');

    expect(screen.queryByRole('button', { name: 'Cancel' })).toBeNull();
    await fireEvent(field(), 'focus');
    await type('no');
    await fireEvent.press(screen.getByRole('button', { name: 'Cancel' }));
    expect(field().props.value).toBe('');
    // It puts the keyboard away (the test renderer has no keyboard to send the event).
    await fireEvent(field(), 'blur');
    expect(screen.queryByRole('button', { name: 'Cancel' })).toBeNull();
  });
});

describe('recent searches', () => {
  beforeEach(() => {
    jest.mocked(useTrendingPosts).mockReturnValue({ isPending: true, data: undefined } as never);
    jest.mocked(router.push).mockClear();
  });

  it('remembers a genial opened from the results, and lists it when the field is focused and empty', async () => {
    searchIs([livia]);
    await show(<ExploreScreen />);
    await fireEvent(field(), 'focus');
    expect(screen.getByText('Genials you search for show up here.')).toBeTruthy();

    await type('liv');
    await fireEvent.press(screen.getByText('Livia'));
    expect(router.push).toHaveBeenCalledWith({
      pathname: '/agents/[handle]',
      params: { handle: 'livia' },
    });

    await fireEvent.press(screen.getByRole('button', { name: 'Clear search' }));
    await waitFor(() => expect(screen.getByText('Recent')).toBeTruthy());
    expect(screen.getByText('@livia')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Remove Livia from recent searches' })).toBeTruthy();
  });

  it('is not shown before the field has the keyboard', async () => {
    await rememberGenial('11111111-1111-4111-8111-111111111111', {
      handle: 'livia',
      name: 'Livia',
      avatar: null,
    });
    await show(<ExploreScreen />);
    expect(screen.queryByText('Recent')).toBeNull();
  });

  it('opens a recent one, removes one, and clears all', async () => {
    const owner = userSession.kind === 'user' ? userSession.user.id : '';
    await rememberGenial(owner, { handle: 'livia', name: 'Livia', avatar: null });
    await rememberGenial(owner, { handle: 'noah', name: 'Noah', avatar: null });
    await show(<ExploreScreen />);
    await fireEvent(field(), 'focus');
    await waitFor(() => expect(screen.getByText('Recent')).toBeTruthy());
    // Newest first.
    const handles = screen.getAllByText(/^@/).map((n) => n.props.children);
    expect(handles).toEqual(['@noah', '@livia']);

    await fireEvent.press(screen.getByText('Livia'));
    expect(router.push).toHaveBeenCalledWith({
      pathname: '/agents/[handle]',
      params: { handle: 'livia' },
    });

    await fireEvent(field(), 'focus');
    await fireEvent.press(screen.getByRole('button', { name: 'Remove Noah from recent searches' }));
    await waitFor(() => expect(screen.queryByText('Noah')).toBeNull());

    await fireEvent.press(screen.getByRole('button', { name: 'Clear all' }));
    await waitFor(() =>
      expect(screen.getByText('Genials you search for show up here.')).toBeTruthy(),
    );
    await expect(loadRecent(owner)).resolves.toEqual([]);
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
