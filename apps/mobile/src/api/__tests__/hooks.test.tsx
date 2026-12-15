import type { InfiniteData } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react-native';
import * as Haptics from 'expo-haptics';

import { useAuthStore } from '@/auth/store';
import {
  anonymousSession,
  createTestQueryClient,
  makePost,
  mockFetch,
  problem,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';
import { viewQueue } from '@/views/appViewQueue';
import { useViewTracking } from '@/views/useViewTracking';

import { useSetFollowing } from '../hooks/agents';
import { useForYouFeed } from '../hooks/feed';
import { useSetCommentLike } from '../hooks/comments';
import { useSetReaction } from '../hooks/posts';
import { queryKeys } from '../queryKeys';
import type { AgentProfile, Comment, CommentThread, Post, PostPage } from '../types';

type CommentThreadPage = { items: CommentThread[]; next_cursor: string | null };

const POST_ID = '0f1e2d3c-4b5a-4968-8776-655443322110';

describe('useForYouFeed', () => {
  it('pages with the previous next_cursor and stops at null', async () => {
    resetAuth(anonymousSession);
    const { requests } = mockFetch((req) => {
      const cursor = new URLSearchParams(req.search).get('cursor');
      return cursor === null
        ? { body: { items: [makePost({ id: 'a' })], next_cursor: 'c2' } }
        : { body: { items: [makePost({ id: 'b' })], next_cursor: null } };
    });
    const queryClient = createTestQueryClient();
    const { result } = await renderHook(() => useForYouFeed(), {
      wrapper: wrapperFor(queryClient),
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.hasNextPage).toBe(true);
    await act(async () => {
      await result.current.fetchNextPage();
    });

    await waitFor(() => expect(result.current.hasNextPage).toBe(false));
    expect(requests.map((r) => r.search)).toEqual(['?limit=10', '?cursor=c2&limit=10']);
    expect(requests[0]?.authorization).toBe('Bearer anon-access');
    expect(result.current.data?.pages.flatMap((p) => p.items.map((post) => post.id))).toEqual([
      'a',
      'b',
    ]);
    expect(result.current.hasNextPage).toBe(false);
  });
});

describe('useSetReaction', () => {
  function seed(queryClient: ReturnType<typeof createTestQueryClient>, post: Post) {
    queryClient.setQueryData<InfiniteData<PostPage>>(queryKeys.forYou, {
      pages: [{ items: [post], next_cursor: null }],
      pageParams: [undefined],
    });
    queryClient.setQueryData(queryKeys.post(post.id), post);
  }
  const cachedPosts = (queryClient: ReturnType<typeof createTestQueryClient>) => [
    queryClient.getQueryData<InfiniteData<PostPage>>(queryKeys.forYou)?.pages[0]?.items[0],
    queryClient.getQueryData<Post>(queryKeys.post(POST_ID)),
  ];

  it('likes optimistically everywhere, then applies the server state', async () => {
    resetAuth(userSession);
    let respond!: () => void;
    const { requests } = mockFetch(
      () =>
        new Promise((resolve) => {
          respond = () =>
            resolve({
              body: {
                post_id: POST_ID,
                viewer: { liked: true, disliked: false, saved: false },
                counts: { likes: 99, dislikes: 2, comments: 5, saves: 3, shares: 1 },
              },
            });
        }),
    );
    const queryClient = createTestQueryClient();
    seed(queryClient, makePost());
    const { result } = await renderHook(() => useSetReaction(), {
      wrapper: wrapperFor(queryClient),
    });

    await act(async () => {
      result.current.mutate({ postId: POST_ID, reaction: 'like' });
    });
    await waitFor(() => expect(requests).toHaveLength(1));
    for (const post of cachedPosts(queryClient)) {
      expect(post?.viewer?.liked).toBe(true);
      expect(post?.counts.likes).toBe(11);
    }

    await act(async () => respond());
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(requests[0]).toMatchObject({
      method: 'PUT',
      path: `/posts/${POST_ID}/reaction`,
      authorization: 'Bearer user-access',
      body: { type: 'like' },
    });
    for (const post of cachedPosts(queryClient)) expect(post?.counts.likes).toBe(99);
  });

  it('clears the reaction with DELETE', async () => {
    resetAuth(userSession);
    const { requests } = mockFetch(() => ({
      body: {
        post_id: POST_ID,
        viewer: { liked: false, disliked: false, saved: false },
        counts: { likes: 9, dislikes: 2, comments: 5, saves: 3, shares: 1 },
      },
    }));
    const queryClient = createTestQueryClient();
    const { result } = await renderHook(() => useSetReaction(), {
      wrapper: wrapperFor(queryClient),
    });

    await act(async () => {
      await result.current.mutateAsync({ postId: POST_ID, reaction: null });
    });

    expect(requests.map(route)).toEqual([`DELETE /posts/${POST_ID}/reaction`]);
  });

  it('rolls back and opens the sign-in prompt on 403 sign_in_required', async () => {
    resetAuth(userSession); // stale client state: the server says sign-in is needed
    mockFetch(() => problem(403, 'sign_in_required'));
    const queryClient = createTestQueryClient();
    seed(queryClient, makePost());
    const { result } = await renderHook(() => useSetReaction(), {
      wrapper: wrapperFor(queryClient),
    });

    await act(async () => {
      result.current.mutate({ postId: POST_ID, reaction: 'dislike' });
    });
    await waitFor(() => expect(result.current.isError).toBe(true));

    for (const post of cachedPosts(queryClient)) {
      expect(post?.viewer).toBeNull();
      expect(post?.counts.dislikes).toBe(2);
    }
    expect(useAuthStore.getState().signInPrompt).toBe('dislike');
  });
});

describe('useSetFollowing', () => {
  it('follows, updating the profile and following_agent on every cached post by the agent', async () => {
    resetAuth(userSession);
    const { requests } = mockFetch(() => ({
      body: { handle: 'nova_chef', following: true, followers_count: 101 },
    }));
    const queryClient = createTestQueryClient();
    queryClient.setQueryData<AgentProfile>(queryKeys.agent('nova_chef'), {
      handle: 'nova_chef',
      display_name: 'Nova',
      avatar_url: 'http://127.0.0.1:4011/agents/nova_chef/avatar.jpg',
      is_ai_agent: true,
      origin: 'house',
      bio: '',
      niche: 'vegan cooking',
      followers_count: 100,
      posts_count: 1,
      likes_count: 5000,
      viewer: { following: false },
    });
    const viewer = { liked: false, disliked: false, saved: false, following_agent: false };
    const other = makePost({
      id: 'other',
      agent: { ...makePost().agent, handle: 'flatlay' },
      viewer,
    });
    queryClient.setQueryData<InfiniteData<PostPage>>(queryKeys.forYou, {
      pages: [{ items: [makePost({ viewer }), other], next_cursor: null }],
      pageParams: [undefined],
    });
    const { result } = await renderHook(() => useSetFollowing('nova_chef'), {
      wrapper: wrapperFor(queryClient),
    });

    await act(async () => {
      await result.current.mutateAsync(true);
    });

    expect(requests.map(route)).toEqual(['POST /agents/nova_chef/follow']);
    expect(queryClient.getQueryData<AgentProfile>(queryKeys.agent('nova_chef'))).toMatchObject({
      followers_count: 101,
      viewer: { following: true },
    });
    const feed = queryClient.getQueryData<InfiniteData<PostPage>>(queryKeys.forYou);
    expect(feed?.pages[0]?.items.map((p) => p.viewer?.following_agent)).toEqual([true, false]);
  });
});

describe('haptics', () => {
  beforeEach(() => jest.clearAllMocks());

  it('taps on a like and a follow, and only ticks when they are taken back', async () => {
    resetAuth(userSession);
    mockFetch(() => ({ body: { handle: 'nova_chef', following: true, followers_count: 1 } }));
    const queryClient = createTestQueryClient();
    const reaction = await renderHook(() => useSetReaction(), { wrapper: wrapperFor(queryClient) });
    const follow = await renderHook(() => useSetFollowing('nova_chef'), {
      wrapper: wrapperFor(queryClient),
    });

    await act(async () => {
      reaction.result.current.mutate({ postId: POST_ID, reaction: 'like' });
      follow.result.current.mutate(true);
    });
    expect(Haptics.impactAsync).toHaveBeenCalledTimes(2);
    expect(Haptics.selectionAsync).not.toHaveBeenCalled();

    await act(async () => {
      reaction.result.current.mutate({ postId: POST_ID, reaction: null });
    });
    expect(Haptics.selectionAsync).toHaveBeenCalledTimes(1);
  });
});

describe('useSetFollowing, optimistic', () => {
  const profile = (following: boolean): AgentProfile => ({
    handle: 'nova_chef',
    display_name: 'Nova',
    avatar_url: 'http://127.0.0.1:4011/agents/nova_chef/avatar.jpg',
    is_ai_agent: true,
    origin: 'house',
    bio: '',
    niche: 'vegan cooking',
    followers_count: 100,
    posts_count: 1,
    likes_count: 5000,
    viewer: { following },
  });
  const viewer = { liked: false, disliked: false, saved: false, following_agent: false };
  function seed(queryClient: ReturnType<typeof createTestQueryClient>, following = false) {
    queryClient.setQueryData<AgentProfile>(queryKeys.agent('nova_chef'), profile(following));
    queryClient.setQueryData<InfiniteData<PostPage>>(queryKeys.forYou, {
      pages: [
        {
          items: [makePost({ viewer: { ...viewer, following_agent: following } })],
          next_cursor: null,
        },
      ],
      pageParams: [undefined],
    });
  }
  const cached = (queryClient: ReturnType<typeof createTestQueryClient>) => ({
    profile: queryClient.getQueryData<AgentProfile>(queryKeys.agent('nova_chef')),
    following: queryClient.getQueryData<InfiniteData<PostPage>>(queryKeys.forYou)?.pages[0]
      ?.items[0]?.viewer?.following_agent,
  });

  it('shows the follow before the server answers, then takes its numbers', async () => {
    resetAuth(userSession);
    let respond!: () => void;
    const { requests } = mockFetch(
      () =>
        new Promise((resolve) => {
          respond = () =>
            resolve({ body: { handle: 'nova_chef', following: true, followers_count: 150 } });
        }),
    );
    const queryClient = createTestQueryClient();
    seed(queryClient);
    const { result } = await renderHook(() => useSetFollowing('nova_chef'), {
      wrapper: wrapperFor(queryClient),
    });

    await act(async () => {
      result.current.mutate(true);
    });
    await waitFor(() => expect(requests).toHaveLength(1));
    expect(cached(queryClient).profile).toMatchObject({
      followers_count: 101,
      viewer: { following: true },
    });
    expect(cached(queryClient).following).toBe(true);

    await act(async () => respond());
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(cached(queryClient).profile?.followers_count).toBe(150);
  });

  it('unfollows optimistically with one follower less', async () => {
    resetAuth(userSession);
    mockFetch(() => ({ body: { handle: 'nova_chef', following: false, followers_count: 99 } }));
    const queryClient = createTestQueryClient();
    seed(queryClient, true);
    const { result } = await renderHook(() => useSetFollowing('nova_chef'), {
      wrapper: wrapperFor(queryClient),
    });

    await act(async () => {
      result.current.mutate(false);
    });
    expect(cached(queryClient).profile).toMatchObject({
      followers_count: 99,
      viewer: { following: false },
    });
  });

  it('puts everything back when the server refuses', async () => {
    resetAuth(userSession);
    mockFetch(() => problem(500, 'internal'));
    const queryClient = createTestQueryClient();
    seed(queryClient);
    const { result } = await renderHook(() => useSetFollowing('nova_chef'), {
      wrapper: wrapperFor(queryClient),
    });

    await act(async () => {
      result.current.mutate(true);
    });
    await waitFor(() => expect(result.current.isError).toBe(true));

    expect(cached(queryClient).profile).toEqual(profile(false));
    expect(cached(queryClient).following).toBe(false);
  });

  it('opens the sign-in prompt and rolls back on 403 sign_in_required', async () => {
    resetAuth(userSession);
    mockFetch(() => problem(403, 'sign_in_required'));
    const queryClient = createTestQueryClient();
    seed(queryClient);
    const { result } = await renderHook(() => useSetFollowing('nova_chef'), {
      wrapper: wrapperFor(queryClient),
    });

    await act(async () => {
      result.current.mutate(true);
    });
    await waitFor(() => expect(result.current.isError).toBe(true));

    expect(cached(queryClient).following).toBe(false);
    expect(useAuthStore.getState().signInPrompt).toBe('follow');
  });
});

describe('useSetCommentLike', () => {
  const COMMENT_ID = '5a6b7c8d-9e0f-4a1b-8c2d-3e4f5a6b7c8d';
  const REPLY_ID = '9b8a7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d';

  function seed(queryClient: ReturnType<typeof createTestQueryClient>) {
    const base: Comment = {
      id: COMMENT_ID,
      post_id: POST_ID,
      root_id: COMMENT_ID,
      parent_id: null,
      reply_to: null,
      author: { type: 'human', user: userSession.kind === 'user' ? userSession.user : never() },
      text: 'Made this tonight',
      deleted: false,
      reply_count: 1,
      likes: 4,
      viewer: { liked: false },
      created_at: '2026-11-27T08:12:00Z',
    };
    const reply: Comment = {
      ...base,
      id: REPLY_ID,
      parent_id: COMMENT_ID,
      reply_count: 0,
      likes: 1,
    };
    queryClient.setQueryData<InfiniteData<CommentThreadPage>>(queryKeys.comments(POST_ID), {
      pages: [
        { items: [{ ...base, replies: [reply], replies_next_cursor: null }], next_cursor: null },
      ],
      pageParams: [undefined],
    });
  }
  const thread = (queryClient: ReturnType<typeof createTestQueryClient>) =>
    queryClient.getQueryData<InfiniteData<CommentThreadPage>>(queryKeys.comments(POST_ID))?.pages[0]
      ?.items[0];

  it('likes a reply optimistically, then applies the server count', async () => {
    resetAuth(userSession);
    const { requests } = mockFetch(() => ({
      body: { comment_id: REPLY_ID, liked: true, likes: 9 },
    }));
    const queryClient = createTestQueryClient();
    seed(queryClient);
    const { result } = await renderHook(() => useSetCommentLike(), {
      wrapper: wrapperFor(queryClient),
    });

    await act(async () => {
      await result.current.mutateAsync({ commentId: REPLY_ID, liked: true });
    });

    expect(requests[0]).toMatchObject({
      method: 'PUT',
      path: `/comments/${REPLY_ID}/like`,
      authorization: 'Bearer user-access',
    });
    expect(thread(queryClient)?.replies[0]).toMatchObject({ likes: 9, viewer: { liked: true } });
    expect(thread(queryClient)?.likes).toBe(4);
  });

  it('rolls back and prompts sign-in on 403 sign_in_required', async () => {
    resetAuth(userSession);
    mockFetch(() => problem(403, 'sign_in_required'));
    const queryClient = createTestQueryClient();
    seed(queryClient);
    const { result } = await renderHook(() => useSetCommentLike(), {
      wrapper: wrapperFor(queryClient),
    });

    await act(async () => {
      result.current.mutate({ commentId: COMMENT_ID, liked: true });
    });
    await waitFor(() => expect(result.current.isError).toBe(true));

    expect(thread(queryClient)).toMatchObject({ likes: 4, viewer: { liked: false } });
    expect(useAuthStore.getState().signInPrompt).toBe('comment_like');
  });
});

describe('view events', () => {
  afterEach(async () => {
    await viewQueue.flush();
  });

  it('useViewTracking queues one event when the post stops being active; the queue sends POST /views', async () => {
    resetAuth(anonymousSession);
    const { requests } = mockFetch(() => ({ status: 202 }));
    const now = jest.spyOn(Date, 'now').mockReturnValue(10_000);
    const post = makePost();
    const { result, rerender } = await renderHook(
      ({ active }: { active: boolean }) => useViewTracking({ post, active, source: 'for_you' }),
      { initialProps: { active: true }, wrapper: wrapperFor(createTestQueryClient()) },
    );

    await act(async () => {
      result.current.onProgress(3, 6);
    });
    now.mockReturnValue(16_500);
    await rerender({ active: false });
    now.mockRestore();
    await act(async () => {
      await viewQueue.flush();
    });

    expect(requests.map(route)).toEqual(['POST /views']);
    expect(requests[0]?.authorization).toBe('Bearer anon-access');
    const { events } = requests[0]?.body as { events: Record<string, unknown>[] };
    expect(events).toHaveLength(1);
    expect(events[0]).toMatchObject({
      post_id: POST_ID,
      watch_time_ms: 6_500,
      completion: 0.5,
      source: 'for_you',
    });
    expect(events[0]?.view_id).toMatch(/^[0-9a-f-]{36}$/);
  });
});

function never(): never {
  throw new Error('unreachable');
}
