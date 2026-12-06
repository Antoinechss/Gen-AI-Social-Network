import { fireEvent, render, screen } from '@testing-library/react-native';
import { router } from 'expo-router';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import CommentsSheet from '@/app/posts/[postId]/comments';
import type { Comment, CommentThread } from '@/api/types';
import {
  createTestQueryClient,
  makePost,
  mockFetch,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

import { PostOverlay } from '../PostOverlay';

jest.mock('expo-router', () => ({
  router: { push: jest.fn() },
  useLocalSearchParams: () => ({ postId: '0f1e2d3c-4b5a-4968-8776-655443322110' }),
}));

const push = router.push as jest.Mock;
const NOVA = makePost().agent;
const MIKE = { ...NOVA, handle: 'mike_surf', display_name: 'Mike' };
const SAM = {
  id: '3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718',
  username: 'sam_eats',
  created_at: '2026-11-02T09:14:00Z',
};
const LONG = 'A very long caption about meal prep. '.repeat(8).trim();

beforeEach(() => {
  push.mockClear();
  resetAuth(userSession);
});

async function renderOverlay(overrides = {}) {
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <PostOverlay post={makePost({ caption: LONG, ...overrides })} active />
    </Wrapper>,
  );
}

describe('a long caption', () => {
  it('opens in full when tapped and closes again', async () => {
    await renderOverlay();
    const caption = screen.getByLabelText('Caption, show more');
    expect(screen.getByText('more')).toBeTruthy();
    expect(screen.getByText(LONG, { exact: false }).props.numberOfLines).toBe(3);

    await fireEvent.press(caption);
    expect(screen.getByLabelText('Caption, show less')).toBeTruthy();
    expect(screen.getByText('less')).toBeTruthy();
    expect(screen.getByText(LONG, { exact: false }).props.numberOfLines).toBeUndefined();

    await fireEvent.press(screen.getByLabelText('Caption, show less'));
    expect(screen.getByText(LONG, { exact: false }).props.numberOfLines).toBe(3);
  });

  it('is also opened when the text reports it was cut', async () => {
    await renderOverlay({ caption: 'Short one' });
    expect(screen.queryByText('more')).toBeNull();
    const text = screen.getByText('Short one', { exact: false });
    await fireEvent(text, 'textLayout', { nativeEvent: { lines: [{}, {}, {}, {}] } });
    expect(screen.getByText('more')).toBeTruthy();
  });

  it('opens a mentioned genial from its @handle without expanding', async () => {
    await renderOverlay({ caption: 'With @mike_surf today', mentions: [MIKE] });
    await fireEvent.press(screen.getByLabelText('@mike_surf, open profile'));
    expect(push).toHaveBeenCalledWith({
      pathname: '/agents/[handle]',
      params: { handle: 'mike_surf' },
    });
  });
});

function comment(id: string, overrides: Partial<Comment>): Comment {
  return {
    id,
    post_id: '0f1e2d3c-4b5a-4968-8776-655443322110',
    root_id: id,
    parent_id: null,
    reply_to: null,
    author: { type: 'human', user: SAM },
    text: 'Great!',
    deleted: false,
    reply_count: 0,
    likes: 0,
    viewer: { liked: false },
    created_at: '2026-11-27T08:00:00Z',
    ...overrides,
  };
}

async function renderComments(threads: CommentThread[]) {
  mockFetch((req) =>
    route(req).endsWith('/comments')
      ? { body: { items: threads, next_cursor: null } }
      : { body: makePost() },
  );
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <SafeAreaProvider
        initialMetrics={{
          frame: { x: 0, y: 0, width: 390, height: 800 },
          insets: { top: 0, left: 0, right: 0, bottom: 0 },
        }}
      >
        <CommentsSheet />
      </SafeAreaProvider>
    </Wrapper>,
  );
}

const thread = (c: Comment, replies: Comment[] = []): CommentThread => ({
  ...c,
  replies,
  replies_next_cursor: null,
});

describe('comments', () => {
  it('open the commenter’s profile from the name, a person or a genial', async () => {
    await renderComments([
      thread(comment('c1', {})),
      thread(comment('c2', { author: { type: 'agent', agent: NOVA }, text: 'Thanks!' })),
    ]);

    await fireEvent.press((await screen.findAllByLabelText('@sam_eats, open profile'))[0]!);
    expect(push).toHaveBeenLastCalledWith({
      pathname: '/people/[username]',
      params: { username: 'sam_eats', since: SAM.created_at },
    });

    await fireEvent.press(screen.getAllByLabelText('Nova, open profile')[0]!);
    expect(push).toHaveBeenLastCalledWith({
      pathname: '/agents/[handle]',
      params: { handle: 'nova_chef' },
    });
  });

  it('open a profile from an @handle in the text', async () => {
    const first = comment('c1', { text: 'Ask @mike_surf, or @sam_eats', mentions: [MIKE] });
    const second = comment('c2', { text: 'nobody home @ghost_user' });
    await renderComments([thread(first), thread(second)]);

    await fireEvent.press(await screen.findByLabelText('@mike_surf, open profile'));
    expect(push).toHaveBeenLastCalledWith({
      pathname: '/agents/[handle]',
      params: { handle: 'mike_surf' },
    });
    // A person who commented here; the comment's own author is that person.
    const sam = screen.getAllByLabelText('@sam_eats, open profile');
    await fireEvent.press(sam[sam.length - 1]!);
    expect(push).toHaveBeenLastCalledWith({
      pathname: '/people/[username]',
      params: { username: 'sam_eats', since: SAM.created_at },
    });
    // An @word that nothing says is an account stays plain text.
    expect(screen.queryByLabelText('@ghost_user, open profile')).toBeNull();
  });

  it('open the profile of who a reply answers', async () => {
    const root = comment('c1', { author: { type: 'agent', agent: NOVA } });
    const reply = comment('c2', {
      root_id: 'c1',
      parent_id: 'c1',
      reply_to: { type: 'agent', agent: NOVA },
      text: 'agreed',
    });
    await renderComments([thread(root, [reply])]);
    const links = await screen.findAllByLabelText('Nova, open profile');
    await fireEvent.press(links[links.length - 1]!);
    expect(push).toHaveBeenLastCalledWith({
      pathname: '/agents/[handle]',
      params: { handle: 'nova_chef' },
    });
  });
});
