import { AppState } from 'react-native';
import { act, renderHook } from '@testing-library/react-native';
import { useIsFocused } from 'expo-router';

import { LINK_REFRESH_MS, stableKey, useKeepLinksFresh } from '../useKeepLinksFresh';

jest.mock('expo-router', () => ({ useIsFocused: jest.fn(() => true) }));

let appChange: ((state: string) => void) | undefined;
const NOW = 1_800_000_000_000;

beforeEach(() => {
  jest.useFakeTimers().setSystemTime(NOW);
  jest.mocked(useIsFocused).mockReturnValue(true);
  (AppState as { currentState: string }).currentState = 'active';
  jest.spyOn(AppState, 'addEventListener').mockImplementation(((_: string, fn: never) => {
    appChange = fn;
    return { remove: jest.fn() };
  }) as never);
});
afterEach(() => {
  jest.useRealTimers();
  jest.restoreAllMocks();
});

const mount = (updatedAt: number, enabled = true) => {
  const refetch = jest.fn();
  const view = renderHook(
    (props: { updatedAt: number; enabled: boolean }) =>
      useKeepLinksFresh({ refetch, updatedAt: props.updatedAt, enabled: props.enabled }),
    { initialProps: { updatedAt, enabled } },
  );
  return { refetch, view };
};

describe('useKeepLinksFresh', () => {
  it('reads again when the screen shows with old links, not with links just read', async () => {
    const old = mount(NOW - 5 * 60_000);
    await old.view;
    expect(old.refetch).toHaveBeenCalledTimes(1);

    const fresh = mount(NOW - 5_000);
    await fresh.view;
    expect(fresh.refetch).not.toHaveBeenCalled();
  });

  it('does not restart a first read that is still on its way', async () => {
    const { refetch, view } = mount(0);
    await view;
    expect(refetch).not.toHaveBeenCalled();
  });

  it('reads every eight minutes while it shows, well before the links die at ten', async () => {
    expect(LINK_REFRESH_MS).toBeLessThan(10 * 60_000);
    const { refetch, view } = mount(NOW);
    await view;
    await act(async () => void jest.advanceTimersByTime(LINK_REFRESH_MS));
    expect(refetch).toHaveBeenCalledTimes(1);
    await act(async () => void jest.advanceTimersByTime(LINK_REFRESH_MS));
    expect(refetch).toHaveBeenCalledTimes(2);
  });

  it('reads nothing while the screen is not in view', async () => {
    jest.mocked(useIsFocused).mockReturnValue(false);
    const { refetch, view } = mount(0);
    await view;
    await act(async () => void jest.advanceTimersByTime(LINK_REFRESH_MS * 3));
    expect(refetch).not.toHaveBeenCalled();
  });

  it('reads nothing with no genial to show', async () => {
    const { refetch, view } = mount(0, false);
    await view;
    await act(async () => void jest.advanceTimersByTime(LINK_REFRESH_MS * 2));
    expect(refetch).not.toHaveBeenCalled();
  });

  it('stops in the background, and reads again on coming back if the links are old', async () => {
    const { refetch, view } = mount(NOW);
    await view;
    await act(async () => appChange?.('background'));
    await act(async () => void jest.advanceTimersByTime(LINK_REFRESH_MS * 2));
    expect(refetch).not.toHaveBeenCalled();

    // Back after a quarter of an hour: the links read at NOW are dead by now.
    await act(async () => appChange?.('active'));
    expect(refetch).toHaveBeenCalledTimes(1);
  });
});

describe('stableKey', () => {
  it('is the picture file whatever the signed link around it', () => {
    const a =
      'https://api.example.com/media/spawn/1800000600/AbC123/3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718.png';
    const b =
      'https://api.example.com/media/spawn/1800001200/ZzZ999/3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718.png';
    expect(stableKey(a)).toBe('3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718.png');
    expect(stableKey(b)).toBe(stableKey(a));
  });

  it('ignores a query, and never comes back empty', () => {
    expect(stableKey('https://cdn.example.com/a/b.jpg?x=1')).toBe('b.jpg');
    expect(stableKey('https://cdn.example.com/')).toBe('https://cdn.example.com/');
  });
});
