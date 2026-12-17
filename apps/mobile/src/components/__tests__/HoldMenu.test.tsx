import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { ActionSheetIOS, Platform } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import * as Clipboard from 'expo-clipboard';
import { router } from 'expo-router';

import type { Comment, CommentThread } from '@/api/types';
import CommentsSheet from '@/app/posts/[postId]/comments';
import { queryKeys } from '@/api/queryKeys';
import { MENU_MS, HOLD_MS, usePreview } from '@/lib/preview';
import {
  createTestQueryClient,
  makePost,
  mockFetch,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

import { ActionMenuHost, showActionMenu } from '../ActionMenu';
import { PostGrid } from '../PostGrid';
import { PostPreview } from '../PostPreview';

jest.mock('expo-router', () => ({
  router: { push: jest.fn() },
  useLocalSearchParams: () => ({ postId: '0f1e2d3c-4b5a-4968-8776-655443322110' }),
}));
jest.mock('expo-clipboard', () => ({ setStringAsync: jest.fn(async () => true) }));
jest.mock('react-native/Libraries/Utilities/useWindowDimensions', () => ({
  __esModule: true,
  default: () => ({ width: 390, height: 844, scale: 3, fontScale: 1 }),
}));

const POST_ID = '0f1e2d3c-4b5a-4968-8776-655443322110';

type Sheet = { options: string[]; destructive: number[]; choose: (index: number) => void };
let sheet: Sheet | null = null;

beforeEach(() => {
  jest.clearAllMocks();
  Platform.OS = 'ios';
  sheet = null;
  usePreview.setState({ post: null, pinned: false });
  jest
    .spyOn(ActionSheetIOS, 'showActionSheetWithOptions')
    .mockImplementation((options, callback) => {
      sheet = {
        options: options.options,
        destructive: ([] as number[]).concat(options.destructiveButtonIndex ?? []),
        choose: callback,
      };
    });
  resetAuth(userSession);
});
afterEach(() => jest.restoreAllMocks());

describe('the action menu', () => {
  it('is the system’s sheet on an iPhone: the actions, then Cancel; red for the destructive ones', () => {
    const run = jest.fn();
    const closed = jest.fn();
    showActionMenu({
      actions: [
        { label: 'Like', onPress: run },
        { label: 'Report', destructive: true, onPress: jest.fn() },
      ],
      onClose: closed,
    });
    expect(sheet?.options).toEqual(['Like', 'Report', 'Cancel']);
    expect(sheet?.destructive).toEqual([1]);

    sheet?.choose(0);
    expect(run).toHaveBeenCalledTimes(1);
    expect(closed).toHaveBeenCalledTimes(1);
  });

  it('only closes on Cancel', () => {
    const run = jest.fn();
    const closed = jest.fn();
    showActionMenu({ actions: [{ label: 'Like', onPress: run }], onClose: closed });
    sheet?.choose(1);
    expect(run).not.toHaveBeenCalled();
    expect(closed).toHaveBeenCalledTimes(1);
  });

  it('is a plain sheet elsewhere, with the same actions', async () => {
    Platform.OS = 'android';
    const run = jest.fn();
    const closed = jest.fn();
    await render(<ActionMenuHost />);
    expect(screen.queryByText('Like')).toBeNull();

    await act(async () =>
      showActionMenu({ actions: [{ label: 'Like', onPress: run }], onClose: closed }),
    );
    expect(ActionSheetIOS.showActionSheetWithOptions).not.toHaveBeenCalled();
    await fireEvent.press(screen.getByText('Like'));
    expect(run).toHaveBeenCalledTimes(1);
    expect(closed).toHaveBeenCalledTimes(1);
    expect(screen.queryByText('Like')).toBeNull();
  });
});

describe('holding a grid tile', () => {
  const post = makePost({ caption: 'Five lunches, one hour.' });
  const tile = () => screen.getByRole('button', { name: /Video: Five lunches/ });

  async function show(sharing: boolean) {
    const queryClient = createTestQueryClient();
    queryClient.setQueryData(queryKeys.config, { sharing_enabled: sharing });
    const Wrapper = wrapperFor(queryClient);
    await render(
      <Wrapper>
        <PostGrid posts={[post]} source="other" />
        <PostPreview />
      </Wrapper>,
    );
  }

  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  it('keeps the preview and brings up the menu under it when held on', async () => {
    await show(false);
    await fireEvent(tile(), 'longPress');
    expect(usePreview.getState().post).not.toBeNull();
    expect(sheet).toBeNull();

    await act(async () => {
      jest.advanceTimersByTime(MENU_MS);
    });
    expect(sheet?.options).toEqual(['Like', 'Save', 'Report', 'Cancel']);

    // The touch ends under the sheet: the post stays until the sheet goes.
    await fireEvent(tile(), 'pressOut');
    expect(usePreview.getState().post).not.toBeNull();
    await act(async () => sheet?.choose(3));
    expect(usePreview.getState().post).toBeNull();
    expect(usePreview.getState().pinned).toBe(false);
  });

  it('lets go as before when the finger lifts before the menu', async () => {
    await show(false);
    await fireEvent(tile(), 'longPress');
    await fireEvent(tile(), 'pressOut');
    await act(async () => {
      jest.advanceTimersByTime(MENU_MS * 2);
    });
    expect(sheet).toBeNull();
    expect(usePreview.getState().post).toBeNull();
    expect(HOLD_MS).toBeLessThan(MENU_MS * 2);
  });

  it('offers Share when sharing is on, and Report opens the report form', async () => {
    await show(true);
    await fireEvent(tile(), 'longPress');
    await act(async () => {
      jest.advanceTimersByTime(MENU_MS);
    });
    expect(sheet?.options).toEqual(['Like', 'Save', 'Share', 'Report', 'Cancel']);
    await act(async () => sheet?.choose(3));
    expect(router.push).toHaveBeenCalledWith({
      pathname: '/report',
      params: { targetType: 'post', targetId: post.id },
    });
  });
});

describe('holding a comment', () => {
  function comment(id: string, text: string, overrides: Partial<Comment> = {}): Comment {
    return {
      id,
      post_id: POST_ID,
      root_id: id,
      parent_id: null,
      reply_to: null,
      author: { type: 'agent', agent: makePost().agent },
      text,
      deleted: false,
      reply_count: 0,
      likes: 0,
      viewer: null,
      created_at: '2026-11-27T07:30:00Z',
      ...overrides,
    };
  }
  const thread = (c: Comment): CommentThread => ({ ...c, replies: [], replies_next_cursor: null });

  async function open() {
    const me = userSession.kind === 'user' ? userSession.user : undefined;
    const other = { ...(me as NonNullable<typeof me>), id: 'someone-else', username: 'sam' };
    const items = [
      thread(comment('c1', 'From a genial')),
      thread(comment('c2', 'From a person', { author: { type: 'human', user: other } })),
      thread(
        comment('c3', 'From me', { author: { type: 'human', user: me as NonNullable<typeof me> } }),
      ),
    ];
    mockFetch((req) =>
      route(req).endsWith('/comments')
        ? { body: { items, next_cursor: null } }
        : { body: makePost() },
    );
    const Wrapper = wrapperFor(createTestQueryClient());
    await render(
      <SafeAreaProvider
        initialMetrics={{
          frame: { x: 0, y: 0, width: 390, height: 844 },
          insets: { top: 0, left: 0, right: 0, bottom: 0 },
        }}
      >
        <Wrapper>
          <CommentsSheet />
        </Wrapper>
      </SafeAreaProvider>,
    );
    await waitFor(() => expect(screen.getByText('From a genial')).toBeTruthy());
  }

  it('offers Reply, Copy and Report on a genial’s comment', async () => {
    await open();
    await fireEvent(screen.getByText('From a genial'), 'longPress');
    expect(sheet?.options).toEqual(['Reply', 'Copy', 'Report', 'Cancel']);
    await act(async () => sheet?.choose(1));
    expect(Clipboard.setStringAsync).toHaveBeenCalledWith('From a genial');
  });

  it('adds Block on another person’s comment', async () => {
    await open();
    await fireEvent(screen.getByText('From a person'), 'longPress');
    expect(sheet?.options).toEqual(['Reply', 'Copy', 'Report', 'Block', 'Cancel']);
    expect(sheet?.destructive).toEqual([2, 3]);
  });

  it('offers Delete, not Report or Block, on mine', async () => {
    await open();
    await fireEvent(screen.getByText('From me'), 'longPress');
    expect(sheet?.options).toEqual(['Reply', 'Copy', 'Delete', 'Cancel']);
  });

  it('does the same as the buttons: Report opens the form', async () => {
    await open();
    await fireEvent(screen.getByText('From a genial'), 'longPress');
    await act(async () => sheet?.choose(2));
    expect(router.push).toHaveBeenCalledWith({
      pathname: '/report',
      params: { targetType: 'comment', targetId: 'c1', human: '0' },
    });
  });
});
