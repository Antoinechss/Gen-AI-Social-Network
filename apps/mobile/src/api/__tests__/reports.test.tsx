import { act, renderHook, waitFor } from '@testing-library/react-native';

import {
  createTestQueryClient,
  mockFetch,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

import { useMyReports, useReport } from '../hooks/reports';

const receipt = (id: string, status: string) => ({
  id,
  target_type: 'comment',
  target_id: '5a6b7c8d-9e0f-4a1b-8c2d-3e4f5a6b7c8d',
  reason: 'hate_or_harassment',
  status,
  created_at: '2026-11-27T10:07:00Z',
});

describe('useReport', () => {
  it('reports a human username with a moderation reason', async () => {
    resetAuth(userSession);
    const { requests } = mockFetch(() => ({
      status: 202,
      body: { ...receipt('r1', 'received'), target_type: 'username' },
    }));
    const { result } = await renderHook(() => useReport(), {
      wrapper: wrapperFor(createTestQueryClient()),
    });

    await act(async () => {
      await result.current.mutateAsync({
        targetType: 'username',
        targetId: '7c1e9a4b-2d3f-4a5b-8c6d-9e0f1a2b3c4d',
        reason: 'private_data',
      });
    });

    expect(requests.map(route)).toEqual(['POST /reports']);
    expect(requests[0]?.body).toEqual({
      target_type: 'username',
      target_id: '7c1e9a4b-2d3f-4a5b-8c6d-9e0f1a2b3c4d',
      reason: 'private_data',
    });
  });
});

describe('useMyReports', () => {
  it('pages GET /me/reports for signed-in users', async () => {
    resetAuth(userSession);
    const { requests } = mockFetch((req) =>
      new URLSearchParams(req.search).get('cursor')
        ? { body: { items: [receipt('b', 'no_action')], next_cursor: null } }
        : { body: { items: [receipt('a', 'action_taken')], next_cursor: 'c2' } },
    );
    const { result } = await renderHook(() => useMyReports(), {
      wrapper: wrapperFor(createTestQueryClient()),
    });

    await waitFor(() => expect(result.current.data?.pages).toHaveLength(1));
    expect(result.current.data?.pages[0]?.items[0]?.status).toBe('action_taken');
    await act(async () => {
      await result.current.fetchNextPage();
    });
    expect(requests.map(route)).toEqual(['GET /me/reports', 'GET /me/reports']);
    expect(result.current.data?.pages[1]?.items[0]?.status).toBe('no_action');
  });
});
