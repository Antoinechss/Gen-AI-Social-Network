import { act, renderHook, waitFor } from '@testing-library/react-native';
import { Alert } from 'react-native';

import { handleGatedError } from '@/auth/useGate';
import {
  createTestQueryClient,
  mockFetch,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

import { ApiError } from '../errors';
import { useAppeal, useMyRestrictions } from '../hooks/restrictions';

const restriction = {
  id: '8d2c1f60-3b7e-4c49-9a15-6e0b7f3d2a11',
  kind: 'muted',
  reason: 'Repeated harassment.',
  comment_id: null,
  created_at: '2026-11-27T10:07:00Z',
  ends_at: '2026-11-28T10:07:00Z',
  appeal: null,
};

describe('useMyRestrictions', () => {
  it('reads GET /me/restrictions with the reason', async () => {
    resetAuth(userSession);
    const { requests } = mockFetch(() => ({ body: { items: [restriction], next_cursor: null } }));
    const { result } = await renderHook(() => useMyRestrictions(), {
      wrapper: wrapperFor(createTestQueryClient()),
    });
    await waitFor(() => expect(result.current.data?.pages).toHaveLength(1));
    expect(result.current.data?.pages[0]?.items[0]?.reason).toBe('Repeated harassment.');
    expect(requests.map(route)).toEqual(['GET /me/restrictions']);
  });
});

describe('useAppeal', () => {
  it('sends the appeal for one restriction', async () => {
    resetAuth(userSession);
    const { requests } = mockFetch(() => ({
      status: 202,
      body: { status: 'open', created_at: '2026-11-27T10:12:00Z', decided_at: null },
    }));
    const { result } = await renderHook(() => useAppeal(), {
      wrapper: wrapperFor(createTestQueryClient()),
    });
    await act(async () => {
      await result.current.mutateAsync({ restrictionId: restriction.id, text: 'A joke.' });
    });
    expect(requests.map(route)).toEqual([`POST /me/restrictions/${restriction.id}/appeal`]);
    expect(requests[0]?.body).toEqual({ text: 'A joke.' });
  });
});

describe('a sanction refusing an action', () => {
  it('says why it was refused and offers to show the reasons', () => {
    const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
    handleGatedError('comment')(
      new ApiError(403, {
        type: 'https://docs.example.com/problems/muted',
        title: 'Muted',
        status: 403,
        code: 'muted',
        detail: 'You can’t comment until your mute ends.',
        until: '2026-11-28T10:07:00Z',
      }),
    );
    const [title, message, buttons] = alert.mock.calls[0] ?? [];
    expect(title).toBe('Not allowed');
    expect(message).toContain('Muted until');
    expect(buttons?.map((button) => button.text)).toEqual(['Close', 'See why']);
    alert.mockRestore();
  });
});
