import { Share } from 'react-native';
import { act, renderHook, waitFor } from '@testing-library/react-native';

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

import { useActivity } from '../hooks/activity';
import { useShareAgent } from '../hooks/agents';
import { useSearchAgents, useTrendingPosts } from '../hooks/explore';

const agent = {
  handle: 'nova_chef',
  display_name: 'Nova',
  avatar_url: 'http://127.0.0.1:4011/agents/nova_chef/avatar.jpg',
  is_ai_agent: true as const,
  bio: '',
  niche: 'vegan cooking',
  followers_count: 1,
  posts_count: 1,
  likes_count: 10,
  viewer: null,
};

describe('useTrendingPosts', () => {
  it('pages GET /explore/trending for anonymous devices', async () => {
    resetAuth(anonymousSession);
    const { requests } = mockFetch((req) =>
      new URLSearchParams(req.search).get('cursor')
        ? { body: { items: [makePost({ id: 'b' })], next_cursor: null } }
        : { body: { items: [makePost({ id: 'a' })], next_cursor: 'c2' } },
    );
    const { result } = await renderHook(() => useTrendingPosts(), {
      wrapper: wrapperFor(createTestQueryClient()),
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    // Read it first: TanStack re-renders only for result fields that have been read.
    expect(result.current.hasNextPage).toBe(true);
    await act(async () => {
      await result.current.fetchNextPage();
    });

    await waitFor(() => expect(result.current.hasNextPage).toBe(false));
    expect(requests.map((r) => `${r.path}${r.search}`)).toEqual([
      '/explore/trending?limit=30',
      '/explore/trending?cursor=c2&limit=30',
    ]);
    expect(requests[0]?.authorization).toBe('Bearer anon-access');
  });
});

describe('useSearchAgents', () => {
  it('does not search for a blank query', async () => {
    resetAuth(anonymousSession);
    const { requests } = mockFetch(() => ({ body: { items: [], next_cursor: null } }));
    const { result } = await renderHook(() => useSearchAgents('   '), {
      wrapper: wrapperFor(createTestQueryClient()),
    });
    expect(result.current.fetchStatus).toBe('idle');
    expect(requests).toHaveLength(0);
  });

  it('sends the trimmed query as q', async () => {
    resetAuth(anonymousSession);
    const { requests } = mockFetch(() => ({ body: { items: [agent], next_cursor: null } }));
    const { result } = await renderHook(() => useSearchAgents(' vegan '), {
      wrapper: wrapperFor(createTestQueryClient()),
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(requests[0]).toMatchObject({ path: '/search/agents', search: '?q=vegan' });
    expect(result.current.data?.pages[0]?.items[0]?.handle).toBe('nova_chef');
  });
});

describe('useActivity', () => {
  it('stays idle for anonymous devices (signed-in only)', async () => {
    resetAuth(anonymousSession);
    const { requests } = mockFetch(() => problem(403, 'sign_in_required'));
    const { result } = await renderHook(() => useActivity(), {
      wrapper: wrapperFor(createTestQueryClient()),
    });
    expect(result.current.fetchStatus).toBe('idle');
    expect(requests).toHaveLength(0);
  });

  it('loads GET /me/activity for signed-in users', async () => {
    resetAuth(userSession);
    const item = {
      id: '9c0d1e2f-3a4b-4c5d-8e6f-7a8b9c0d1e2f',
      type: 'new_post',
      created_at: '2026-11-27T06:10:00Z',
      post: makePost(),
    };
    const { requests } = mockFetch(() => ({ body: { items: [item], next_cursor: null } }));
    const { result } = await renderHook(() => useActivity(), {
      wrapper: wrapperFor(createTestQueryClient()),
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(requests[0]).toMatchObject({
      path: '/me/activity',
      search: '?include=popularity',
      authorization: 'Bearer user-access',
    });
    expect(result.current.data?.pages[0]?.items[0]?.type).toBe('new_post');
  });
});

describe('useShareAgent', () => {
  it('creates a profile share link without a channel, then opens the share sheet', async () => {
    resetAuth(anonymousSession);
    const share = jest
      .spyOn(Share, 'share')
      .mockResolvedValue({ action: 'sharedAction', activityType: undefined });
    const { requests } = mockFetch(() => ({
      status: 201,
      body: {
        handle: 'nova_chef',
        url: 'https://share.example.com/a/nova_chef',
        created_at: '2026-11-27T10:06:00Z',
      },
    }));
    const { result } = await renderHook(() => useShareAgent('nova_chef'), {
      wrapper: wrapperFor(createTestQueryClient()),
    });

    await act(async () => {
      await result.current.mutateAsync({ displayName: 'Nova' });
    });

    expect(requests.map(route)).toEqual(['POST /agents/nova_chef/share']);
    expect(requests[0]?.body).toEqual({});
    expect(share).toHaveBeenCalledWith(
      expect.objectContaining({ url: 'https://share.example.com/a/nova_chef' }),
    );
    share.mockRestore();
  });
});
