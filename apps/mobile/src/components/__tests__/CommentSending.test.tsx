import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { Alert, FlatList } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import type { Comment, CommentThread } from '@/api/types';
import CommentsSheet from '@/app/posts/[postId]/comments';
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

jest.mock('expo-router', () => ({
  router: { push: jest.fn() },
  useLocalSearchParams: () => ({ postId: '0f1e2d3c-4b5a-4968-8776-655443322110' }),
}));

const POST_ID = '0f1e2d3c-4b5a-4968-8776-655443322110';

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
    likes: 3,
    viewer: null,
    created_at: '2026-11-27T07:30:00Z',
    ...overrides,
  };
}

const thread = (c: Comment): CommentThread => ({ ...c, replies: [], replies_next_cursor: null });
const FIRST = thread(comment('c1', 'First thread'));
const SECOND = thread(comment('c2', 'Second thread'));

type Answer = { status?: number; body?: unknown };

/** The sheet, with the answer to the next `POST` held until the test gives it. */
async function open() {
  let answer: (reply: Answer) => void = () => undefined;
  const server = mockFetch((req) => {
    if (route(req) === `POST /posts/${POST_ID}/comments`) {
      return new Promise<Answer>((resolve) => (answer = resolve));
    }
    if (route(req).endsWith('/comments')) {
      return { body: { items: [FIRST, SECOND], next_cursor: null } };
    }
    return { body: makePost() };
  });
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
  await waitFor(() => expect(screen.getByText('First thread')).toBeTruthy());
  return {
    posts: () => server.requests.filter((req) => req.method === 'POST'),
    answer: (reply: Answer) => act(async () => answer(reply)),
  };
}

const input = () => screen.getByPlaceholderText(/Add a comment|Write a reply/);
const write = (text: string) => fireEvent.changeText(input(), text);
const send = () => fireEvent.press(screen.getByLabelText('Send'));
const grow = () => fireEvent(screen.getByTestId('comments-list'), 'contentSizeChange', 390, 999);
const texts = () =>
  screen.getAllByText(/thread|^Hello/).map((node) => [node.props.children].flat(3).join('').trim());

beforeEach(() => resetAuth(userSession));
afterEach(() => jest.restoreAllMocks());

describe('sending a comment', () => {
  it('shows it at once, faded, at the top, and scrolls there', async () => {
    const scroll = jest.spyOn(FlatList.prototype, 'scrollToOffset');
    const sheet = await open();

    await write('Hello there');
    await send();
    await grow();

    expect(screen.getByTestId('comment-pending')).toHaveStyle({ opacity: 0.5 });
    expect(screen.getByText('Hello there')).toBeTruthy();
    expect(input().props.value).toBe('');
    expect(scroll).toHaveBeenCalledWith(expect.objectContaining({ offset: 0 }));

    const mine = comment('c3', 'Hello there', {
      author: { type: 'human', user: userSession.kind === 'user' ? userSession.user : never() },
    });
    await sheet.answer({ status: 201, body: mine });

    await waitFor(() => expect(screen.queryByTestId('comment-pending')).toBeNull());
    expect(screen.getAllByText('Hello there')).toHaveLength(1);
  });

  it('puts a reply in its own thread and scrolls to that thread', async () => {
    const scroll = jest.spyOn(FlatList.prototype, 'scrollToIndex').mockImplementation(() => {});
    const sheet = await open();

    await fireEvent.press(screen.getAllByText('Reply')[0]!);
    await write('Hello back');
    await send();
    await grow();

    // Under the first thread, above the second.
    expect(texts()).toEqual(['First thread', 'Hello back', 'Second thread']);
    expect(scroll).toHaveBeenCalledWith(expect.objectContaining({ index: 0, viewPosition: 1 }));
    expect(sheet.posts()[0]?.body).toEqual({ text: 'Hello back', parent_id: 'c1' });

    await sheet.answer({
      status: 201,
      body: comment('c4', 'Hello back', { root_id: 'c1', parent_id: 'c1' }),
    });
    await waitFor(() => expect(screen.queryByTestId('comment-pending')).toBeNull());
    expect(texts()).toEqual(['First thread', 'Hello back', 'Second thread']);
  });

  it('takes it back out if refused, gives the text back and says why', async () => {
    const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
    const sheet = await open();

    await fireEvent.press(screen.getAllByText('Reply')[0]!);
    await write('Hello back');
    await send();
    await sheet.answer(problem(422, 'comment_blocked'));

    await waitFor(() => expect(screen.queryByTestId('comment-pending')).toBeNull());
    expect(screen.queryByText('Hello back')).toBeNull();
    expect(input().props.value).toBe('Hello back');
    expect(screen.getByPlaceholderText('Write a reply…')).toBeTruthy();
    expect(alert).toHaveBeenCalledWith('Comment not sent', 'comment_blocked');
    // Not tried again by itself.
    expect(sheet.posts()).toHaveLength(1);
  });

  it('sends once however fast Send is pressed', async () => {
    const sheet = await open();

    await write('Hello there');
    await send();
    // Another one while the first is still on its way.
    await write('Hello again');
    await send();

    expect(sheet.posts()).toHaveLength(1);
  });
});

function never(): never {
  throw new Error('the session is a user');
}
