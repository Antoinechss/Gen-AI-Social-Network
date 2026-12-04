import { act, renderHook, waitFor } from '@testing-library/react-native';
import { AppState, type AppStateStatus } from 'react-native';

import { useAuthStore } from '@/auth/store';
import { mockFetch, resetAuth, userSession } from '@/test/utils';

import { appEventQueue, useAppEvents } from '../appEvents';

const kinds = (requests: { body: unknown }[]) =>
  requests.flatMap((r) => (r.body as { events: { kind: string }[] }).events.map((e) => e.kind));

describe('useAppEvents', () => {
  let change: (state: AppStateStatus) => void = () => undefined;

  beforeEach(() => {
    appEventQueue.clear();
    jest.spyOn(AppState, 'addEventListener').mockImplementation((_, listener) => {
      change = listener;
      return { remove: jest.fn() };
    });
  });
  afterEach(() => jest.restoreAllMocks());

  it('opens on mount, ignores a passing inactive, and closes in the background', async () => {
    resetAuth(userSession);
    const { requests } = mockFetch(() => ({ status: 202 }));
    const { unmount } = await renderHook(() => useAppEvents(true));
    await waitFor(() => expect(kinds(requests)).toEqual(['app_open']));
    await act(async () => change('inactive'));
    await act(async () => appEventQueue.flush());
    expect(kinds(requests)).toEqual(['app_open']);
    await act(async () => change('background'));
    await act(async () => appEventQueue.flush());
    await waitFor(() => expect(kinds(requests)).toEqual(['app_open', 'app_close']));
    await unmount();
  });

  it('starts a new session, with nothing carried over, when the identity changes', async () => {
    resetAuth(userSession);
    const { requests } = mockFetch(() => ({ status: 202 }));
    const { unmount } = await renderHook(() => useAppEvents(true));
    await waitFor(() => expect(requests).toHaveLength(1));
    await act(async () =>
      useAuthStore
        .getState()
        .setSession({ kind: 'anonymous', accessToken: 'a', refreshToken: 'r' }),
    );
    await waitFor(() => expect(requests).toHaveLength(2));
    const sessions = requests.map(
      (r) => (r.body as { events: { session_id: string }[] }).events[0]?.session_id,
    );
    expect(kinds(requests)).toEqual(['app_open', 'app_open']);
    expect(sessions[0]).not.toBe(sessions[1]);
    await unmount();
  });
});
