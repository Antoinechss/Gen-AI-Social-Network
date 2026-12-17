import { act, fireEvent, render, screen } from '@testing-library/react-native';

import type { Post } from '@/api/types';
import { createTestQueryClient, makePost, resetAuth, userSession, wrapperFor } from '@/test/utils';

import { FeedItem } from '../FeedItem';

jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));
jest.mock('@/views/useViewTracking', () => ({
  useViewTracking: () => ({ onProgress: jest.fn() }),
}));
jest.mock('expo-video', () => ({ useVideoPlayer: jest.fn(), VideoView: () => null }));
jest.mock('react-native-safe-area-context', () => ({
  ...jest.requireActual('react-native-safe-area-context'),
  SafeAreaProvider: ({ children }: { children: React.ReactNode }) => children,
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

const image = (n: number) => ({
  url: `https://cdn.example.com/media/${n}.jpg`,
  width: 800,
  height: 1000,
  alt_text: `Photo number ${n}`,
});
const photoPost = (count: number): Post =>
  makePost({
    media: {
      type: 'image',
      url: image(1).url,
      thumbnail_url: image(1).url,
      duration_s: null,
      aspect_ratio: '4:5',
    },
    images: Array.from({ length: count }, (_, i) => image(i + 1)),
  });

beforeEach(() => jest.useFakeTimers());
afterEach(() => jest.useRealTimers());

async function show(post: Post, preload = true) {
  resetAuth(userSession);
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <FeedItem post={post} height={800} active preload={preload} source="for_you" />
    </Wrapper>,
  );
  return screen.getByTestId('media-frame');
}

describe('a photo post opens full screen', () => {
  it('on a tap that stays alone, with every photo to swipe through', async () => {
    const frame = await show(photoPost(3));
    await fireEvent.press(frame);
    expect(screen.queryByTestId('image-viewer')).toBeNull();

    await act(async () => void jest.advanceTimersByTime(300));

    expect(screen.getByTestId('image-viewer')).toBeTruthy();
    expect(screen.getByText('Photo 1 of 3')).toBeTruthy();
    expect(screen.getByLabelText('Photo number 3')).toBeTruthy();
  });

  it('not on a double tap, which likes it', async () => {
    const frame = await show(photoPost(2));
    await fireEvent.press(frame);
    await fireEvent.press(frame);
    await act(async () => void jest.advanceTimersByTime(1000));
    expect(screen.queryByTestId('image-viewer')).toBeNull();
  });

  it('closes with its X', async () => {
    const frame = await show(photoPost(2));
    await fireEvent.press(frame);
    await act(async () => void jest.advanceTimersByTime(300));
    await fireEvent.press(screen.getByRole('button', { name: 'Close' }));
    expect(screen.queryByTestId('image-viewer')).toBeNull();
  });
});

describe('a video post', () => {
  it('has no viewer: a tap does nothing', async () => {
    const frame = await show(makePost(), false);
    await fireEvent.press(frame);
    await act(async () => void jest.advanceTimersByTime(1000));
    expect(screen.queryByTestId('image-viewer')).toBeNull();
  });
});
