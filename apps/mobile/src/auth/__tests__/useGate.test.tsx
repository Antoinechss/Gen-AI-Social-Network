import { act, renderHook } from '@testing-library/react-native';

import { anonymousSession, resetAuth, userSession } from '@/test/utils';

import { useAuthStore } from '../store';
import { useGate } from '../useGate';

describe('useGate', () => {
  it('opens the sign-in prompt instead of running a user-only action for anonymous users', async () => {
    resetAuth(anonymousSession);
    const run = jest.fn();
    const { result } = await renderHook(() => useGate());

    let ran = true;
    await act(async () => {
      ran = result.current('like', run);
    });

    expect(ran).toBe(false);
    expect(run).not.toHaveBeenCalled();
    expect(useAuthStore.getState().signInPrompt).toBe('like');
  });

  it('runs share for anonymous users', async () => {
    resetAuth(anonymousSession);
    const run = jest.fn();
    const { result } = await renderHook(() => useGate());

    await act(async () => {
      result.current('share', run);
    });

    expect(run).toHaveBeenCalledTimes(1);
    expect(useAuthStore.getState().signInPrompt).toBeNull();
  });

  it('runs every action for signed-in users', async () => {
    resetAuth(userSession);
    const run = jest.fn();
    const { result } = await renderHook(() => useGate());

    await act(async () => {
      for (const action of ['like', 'dislike', 'comment', 'save', 'follow', 'report'] as const) {
        result.current(action, run);
      }
    });

    expect(run).toHaveBeenCalledTimes(6);
    expect(useAuthStore.getState().signInPrompt).toBeNull();
  });
});
