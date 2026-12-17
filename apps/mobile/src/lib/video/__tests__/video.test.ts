import { act, renderHook } from '@testing-library/react-native';
import { setVideoCacheSizeAsync, useVideoPlayer } from 'expo-video';

import { cachedSource, setupVideoCache, START_EARLY, VIDEO_CACHE_BYTES } from '@/lib/video/cache';
import { LOADER_AFTER_MS, RETRY_AFTER_MS, useStall } from '@/lib/video/useStall';
import { useWarmVideo } from '@/lib/video/useWarmVideo';

jest.mock('expo-video', () => ({
  setVideoCacheSizeAsync: jest.fn(async () => undefined),
  useVideoPlayer: jest.fn(),
}));

async function tick(ms: number) {
  await act(async () => {
    jest.advanceTimersByTime(ms);
  });
}

beforeEach(() => jest.useFakeTimers());
afterEach(() => jest.useRealTimers());

describe('the video cache', () => {
  it('keeps about 500 MB of videos', async () => {
    await setupVideoCache();
    expect(setVideoCacheSizeAsync).toHaveBeenCalledWith(VIDEO_CACHE_BYTES);
    expect(VIDEO_CACHE_BYTES).toBe(500 * 1024 * 1024);
  });

  it('carries on when a player already exists', async () => {
    jest.mocked(setVideoCacheSizeAsync).mockRejectedValueOnce(new Error('players exist'));
    await expect(setupVideoCache()).resolves.toBeUndefined();
  });

  it('reads a video through the cache', async () => {
    expect(cachedSource('https://media/v.mp4')).toEqual({
      uri: 'https://media/v.mp4',
      useCaching: true,
    });
  });

  it('starts on a little buffer', async () => {
    expect(START_EARLY).toEqual({ waitsToMinimizeStalling: false, minBufferForPlayback: 1 });
  });
});

describe('useWarmVideo', () => {
  it('loads a video silent and cached, and nothing when there is none', async () => {
    const player = { muted: false, bufferOptions: {} };
    jest.mocked(useVideoPlayer).mockImplementation(((
      source: unknown,
      setup?: (p: unknown) => void,
    ) => {
      if (source) setup?.(player);
      return player;
    }) as unknown as typeof useVideoPlayer);

    await renderHook(() => useWarmVideo(undefined));
    expect(jest.mocked(useVideoPlayer).mock.calls[0]?.[0]).toBeNull();

    await renderHook(() => useWarmVideo('https://media/intro.mp4'));
    expect(jest.mocked(useVideoPlayer).mock.calls[1]?.[0]).toEqual({
      uri: 'https://media/intro.mp4',
      useCaching: true,
    });
    expect(player.muted).toBe(true);
    expect(player.bufferOptions).toEqual(START_EARLY);
  });
});

describe('useStall', () => {
  it('says nothing for a video that is not waiting', async () => {
    const { result } = await renderHook(() => useStall(false, false));
    await tick(RETRY_AFTER_MS * 2);
    expect(result.current.stall).toBe('none');
  });

  it('shows the loader after 1 s and Retry after 15 s', async () => {
    const { result } = await renderHook(() => useStall(true, false));
    await tick(LOADER_AFTER_MS - 1);
    expect(result.current.stall).toBe('none');
    await tick(1);
    expect(result.current.stall).toBe('loading');
    await tick(RETRY_AFTER_MS - LOADER_AFTER_MS - 1);
    expect(result.current.stall).toBe('loading');
    await tick(1);
    expect(result.current.stall).toBe('retry');
  });

  it('is quiet again as soon as the video plays', async () => {
    const { result, rerender } = await renderHook(
      ({ waiting }: { waiting: boolean }) => useStall(waiting, false),
      {
        initialProps: { waiting: true },
      },
    );
    await tick(LOADER_AFTER_MS);
    expect(result.current.stall).toBe('loading');
    await rerender({ waiting: false });
    expect(result.current.stall).toBe('none');
    // and its old timers do not fire later
    await tick(RETRY_AFTER_MS);
    expect(result.current.stall).toBe('none');
  });

  it('offers Retry at once when the player failed, and counts again after a Retry', async () => {
    const { result, rerender } = await renderHook(
      ({ failed }: { failed: boolean }) => useStall(true, failed),
      {
        initialProps: { failed: true },
      },
    );
    expect(result.current.stall).toBe('retry');

    await rerender({ failed: false });
    await act(async () => result.current.restart());
    expect(result.current.stall).toBe('none');
    await tick(LOADER_AFTER_MS);
    expect(result.current.stall).toBe('loading');
    await tick(RETRY_AFTER_MS);
    expect(result.current.stall).toBe('retry');
  });
});
