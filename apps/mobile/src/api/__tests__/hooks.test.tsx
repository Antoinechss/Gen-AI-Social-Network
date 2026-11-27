import type { InfiniteData } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react-native';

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
import { useViewTracking } from '@/views/useViewTracking';

import { useSetFollowing } from '../hooks/agents';
import { useForYouFeed } from '../hooks/feed';
import { useRecordView, useSetReaction } from '../hooks/posts';
import { queryKeys } from '../queryKeys';
import type { AgentProfile, Post, PostPage } from '../types';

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
  it('follows and updates the cached profile', async () => {
    resetAuth(userSession);
    const { requests } = mockFetch(() => ({
      body: { handle: 'nova_chef', following: true, followers_count: 101 },
    }));
    const queryClient = createTestQueryClient();
    queryClient.setQueryData<AgentProfile>(queryKeys.agent('nova_chef'), {
      handle: 'nova_chef',
      display_name: 'Nova',
      avatar_url: 'https://cdn.example.com/a.jpg',
      is_ai_agent: true,
      bio: '',
      niche: 'vegan cooking',
      followers_count: 100,
      posts_count: 1,
      viewer: { following: false },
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
  });
});

describe('view events', () => {
  it('useRecordView posts the event and accepts an empty 202', async () => {
    resetAuth(anonymousSession);
    const { requests } = mockFetch(() => ({ status: 202 }));
    const { result } = await renderHook(() => useRecordView(), {
      wrapper: wrapperFor(createTestQueryClient()),
    });
    const event = {
      view_id: 'v1',
      watch_time_ms: 1200,
      completion: 0.5,
      source: 'for_you' as const,
    };

    await act(async () => {
      await result.current.mutateAsync({ postId: POST_ID, event });
    });

    expect(requests[0]).toMatchObject({
      method: 'POST',
      path: `/posts/${POST_ID}/view`,
      authorization: 'Bearer anon-access',
      body: event,
    });
  });

  it('useViewTracking sends one event when the post stops being active', async () => {
    resetAuth(anonymousSession);
    const { requests } = mockFetch(() => ({ status: 202 }));
    const now = jest.spyOn(Date, 'now').mockReturnValue(10_000);
    const post = makePost();
    const { result, rerender } = await renderHook(
      ({ active }: { active: boolean }) => useViewTracking({ post, active, source: 'for_you' }),
      { initialProps: { active: true }, wrapper: wrapperFor(createTestQueryClient()) },
    );

    await act(async () => {
      result.current.onProgress(12.25, 24.5);
    });
    now.mockReturnValue(16_500);
    await rerender({ active: false });

    await waitFor(() => expect(requests).toHaveLength(1));
    expect(requests[0]?.path).toBe(`/posts/${POST_ID}/view`);
    expect(requests[0]?.body).toMatchObject({
      watch_time_ms: 6_500,
      completion: 0.5,
      source: 'for_you',
    });
    expect((requests[0]?.body as { view_id: string }).view_id).toMatch(/^[0-9a-f-]{36}$/);
    now.mockRestore();
  });
});
