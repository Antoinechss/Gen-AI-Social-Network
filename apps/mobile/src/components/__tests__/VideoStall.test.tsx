import { act, fireEvent, render, screen } from '@testing-library/react-native';

import { PostMedia } from '@/components/PostMedia';
import { LOADER_AFTER_MS, RETRY_AFTER_MS } from '@/lib/video/useStall';
import { usePrefersReducedMotion } from '@/theme/motion';
import { makePost } from '@/test/utils';

const mockPlayer = {
  play: jest.fn(),
  pause: jest.fn(),
  replaceAsync: jest.fn(async () => undefined),
  duration: 10,
  bufferOptions: {},
};
const mockSources: unknown[] = [];
const mockSetups: ((player: Record<string, unknown>) => void)[] = [];
const mockEvents: Record<string, (payload: unknown) => void> = {};

jest.mock('expo-video', () => ({
  useVideoPlayer: (source: unknown, setup: (player: Record<string, unknown>) => void) => {
    mockSources.push(source);
    mockSetups.push(setup);
    return mockPlayer;
  },
  VideoView: () => null,
}));
jest.mock('expo', () => ({
  ...jest.requireActual('expo'),
  useEventListener: (_player: unknown, event: string, handler: (payload: unknown) => void) => {
    mockEvents[event] = handler;
  },
}));
jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => false) }));

const video = makePost().media;

async function emit(event: string, payload: unknown) {
  await act(async () => mockEvents[event]?.(payload));
}

async function tick(ms: number) {
  await act(async () => {
    jest.advanceTimersByTime(ms);
  });
}

beforeEach(() => {
  jest.useFakeTimers();
  jest.clearAllMocks();
  mockSources.length = 0;
  mockSetups.length = 0;
  jest.mocked(usePrefersReducedMotion).mockReturnValue(false);
});
afterEach(() => jest.useRealTimers());

describe('a video that is slow to start', () => {
  it('reads the video through the cache, and starts on a little buffer', async () => {
    await render(<PostMedia media={video} active preload />);
    expect(mockSources[0]).toEqual({ uri: video.url, useCaching: true });
    const player: Record<string, unknown> = {};
    mockSetups[0]?.(player);
    expect(player.bufferOptions).toEqual({
      waitsToMinimizeStalling: false,
      minBufferForPlayback: 1,
    });
  });

  it('shows a loader after 1 s, then Retry after 15 s', async () => {
    await render(<PostMedia media={video} active preload />);
    expect(screen.queryByTestId('video-loader')).toBeNull();

    await tick(LOADER_AFTER_MS);
    expect(screen.getByTestId('video-loader')).toBeTruthy();
    expect(screen.getByTestId('video-poster')).toBeTruthy();
    expect(screen.queryByTestId('video-retry')).toBeNull();

    await tick(RETRY_AFTER_MS);
    expect(screen.getByTestId('video-retry')).toBeTruthy();
    expect(screen.queryByTestId('video-loader')).toBeNull();
  });

  it('shows nothing when it starts in time, and the loader goes when it plays', async () => {
    await render(<PostMedia media={video} active preload />);
    await emit('playingChange', { isPlaying: true });
    await tick(RETRY_AFTER_MS);
    expect(screen.queryByTestId('video-loader')).toBeNull();
    expect(screen.queryByTestId('video-retry')).toBeNull();

    await emit('playingChange', { isPlaying: false });
    await tick(LOADER_AFTER_MS);
    expect(screen.getByTestId('video-loader')).toBeTruthy();
    await emit('playingChange', { isPlaying: true });
    expect(screen.queryByTestId('video-loader')).toBeNull();
  });

  it('shows nothing for a post that is not on screen', async () => {
    await render(<PostMedia media={video} active={false} preload />);
    await tick(RETRY_AFTER_MS);
    expect(screen.queryByTestId('video-loader')).toBeNull();
    expect(screen.queryByTestId('video-retry')).toBeNull();
  });

  it('offers Retry at once when the player fails, and Retry loads it again and plays', async () => {
    await render(<PostMedia media={video} active preload />);
    await emit('statusChange', { status: 'error' });
    expect(screen.getByTestId('video-retry')).toBeTruthy();

    await fireEvent.press(screen.getByTestId('video-retry'));
    expect(mockPlayer.replaceAsync).toHaveBeenCalledWith({ uri: video.url, useCaching: true });
    await act(async () => undefined);
    expect(mockPlayer.play).toHaveBeenCalled();
    expect(screen.queryByTestId('video-retry')).toBeNull();

    // and a second wait starts counting again
    await tick(LOADER_AFTER_MS);
    expect(screen.getByTestId('video-loader')).toBeTruthy();
  });

  it('puts Retry back when loading again fails', async () => {
    mockPlayer.replaceAsync.mockRejectedValueOnce(new Error('offline'));
    await render(<PostMedia media={video} active preload />);
    await emit('statusChange', { status: 'error' });
    await fireEvent.press(screen.getByTestId('video-retry'));
    await act(async () => undefined);
    expect(screen.getByTestId('video-retry')).toBeTruthy();
  });

  it('says it in words, with no spinner, under Reduce Motion', async () => {
    jest.mocked(usePrefersReducedMotion).mockReturnValue(true);
    await render(<PostMedia media={video} active preload />);
    await tick(LOADER_AFTER_MS);
    expect(screen.getByText('Loading…')).toBeTruthy();
  });
});
