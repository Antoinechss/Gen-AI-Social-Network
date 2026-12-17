import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { AppState, type AppStateStatus } from 'react-native';

import { useSound } from '@/lib/sound';
import { DOUBLE_TAP_MS } from '@/lib/useTaps';
import { createTestQueryClient, makePost, resetAuth, userSession, wrapperFor } from '@/test/utils';

import { FeedItem } from '../FeedItem';

interface Player {
  url: string;
  playing: boolean;
  muted: boolean;
}

const mockPlayers: Player[] = [];
jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));
jest.mock('@/views/useViewTracking', () => ({
  useViewTracking: () => ({ onProgress: jest.fn() }),
}));
jest.mock('expo', () => ({ ...jest.requireActual('expo'), useEventListener: jest.fn() }));
jest.mock('expo-video', () => {
  const { useState } = jest.requireActual<typeof import('react')>('react');
  return {
    useVideoPlayer: (source: { uri: string }) =>
      useState(() => {
        const player = {
          url: source.uri,
          playing: false,
          muted: false,
          duration: 10,
          play: () => (player.playing = true),
          pause: () => (player.playing = false),
        };
        mockPlayers.push(player);
        return player;
      })[0],
    VideoView: () => null,
  };
});

const video = makePost();
const other = makePost({
  id: 'b2',
  media: { ...video.media, url: 'https://cdn.example.com/b.m3u8' },
});
const photo = makePost({ media: { ...video.media, type: 'image' } });
const playerOf = (url: string) => mockPlayers.find((player) => player.url === url) as Player;

const Wrapper = wrapperFor(createTestQueryClient());
const item = (post = video, active = true) => (
  <Wrapper>
    <FeedItem post={post} height={800} active={active} preload source="for_you" />
  </Wrapper>
);

const tap = () =>
  fireEvent.press(screen.getByTestId('media-frame'), {
    nativeEvent: { locationX: 1, locationY: 1 },
  });
const wait = () => act(async () => void jest.advanceTimersByTime(DOUBLE_TAP_MS + 1));

beforeEach(() => {
  jest.useFakeTimers();
  mockPlayers.length = 0;
  useSound.setState({ muted: false });
  resetAuth(userSession);
});
afterEach(() => {
  jest.useRealTimers();
  jest.restoreAllMocks();
});

describe('pausing a video', () => {
  it('pauses on one tap, with a play mark, and plays again on the next', async () => {
    await render(item());
    expect(playerOf(video.media.url).playing).toBe(true);

    await tap();
    await wait();
    expect(playerOf(video.media.url).playing).toBe(false);
    expect(screen.getByTestId('video-paused')).toBeTruthy();
    expect(screen.getByLabelText('Play video')).toBeTruthy();

    await tap();
    await wait();
    expect(playerOf(video.media.url).playing).toBe(true);
    expect(screen.queryByTestId('video-paused')).toBeNull();
  });

  it('keeps playing through a double tap', async () => {
    useSound.setState({ muted: false });
    await render(item(makePost({ viewer: { liked: true } as never })));

    await tap();
    await tap();
    await wait();

    expect(playerOf(video.media.url).playing).toBe(true);
    expect(screen.queryByTestId('video-paused')).toBeNull();
    expect(screen.getByTestId('heart-pop')).toBeTruthy();
  });

  it('plays again when a paused video is left and come back to', async () => {
    const { rerender } = await render(item());
    await tap();
    await wait();

    await rerender(item(video, false));
    expect(playerOf(video.media.url).playing).toBe(false);
    await rerender(item(video, true));

    expect(playerOf(video.media.url).playing).toBe(true);
    expect(screen.queryByTestId('video-paused')).toBeNull();
  });

  it('plays again when the app comes back from the background', async () => {
    const listeners: ((state: AppStateStatus) => void)[] = [];
    jest.spyOn(AppState, 'addEventListener').mockImplementation((_type, listener) => {
      listeners.push(listener);
      return { remove: jest.fn() };
    });
    const go = (state: AppStateStatus) => act(async () => listeners.forEach((l) => l(state)));
    await render(item());
    await tap();
    await wait();

    // A glance at Control Centre is not leaving: it stays paused.
    await go('inactive');
    await go('active');
    expect(playerOf(video.media.url).playing).toBe(false);

    await go('background');
    await go('active');
    expect(playerOf(video.media.url).playing).toBe(true);
    expect(screen.queryByTestId('video-paused')).toBeNull();
  });
});

describe('the sound button', () => {
  it('is on by default, and the choice holds for the next video', async () => {
    await render(item());
    expect(playerOf(video.media.url).muted).toBe(false);

    await fireEvent.press(screen.getByLabelText('Turn sound off'));
    expect(playerOf(video.media.url).muted).toBe(true);
    // Muting is not pausing.
    expect(playerOf(video.media.url).playing).toBe(true);

    await render(item(other));
    expect(playerOf(other.media.url).muted).toBe(true);
    expect(screen.getAllByLabelText('Turn sound on').length).toBeGreaterThan(0);
  });

  it('is not there on a photo', async () => {
    await render(item(photo));
    expect(screen.queryByLabelText(/Turn sound/)).toBeNull();
  });
});
