import { act, fireEvent, render, screen } from '@testing-library/react-native';

import type { Post } from '@/api/types';
import { send } from '@/test/gestures';
import { createTestQueryClient, makePost, resetAuth, userSession, wrapperFor } from '@/test/utils';

import { FeedItem } from '../FeedItem';
import { ZoomableImage } from '../spawn/ZoomableImage';

jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));
jest.mock('@/views/useViewTracking', () => ({
  useViewTracking: () => ({ onProgress: jest.fn() }),
}));
jest.mock('expo-video', () => ({ useVideoPlayer: jest.fn(), VideoView: () => null }));
jest.mock('react-native-safe-area-context', () => ({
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

describe('double tap to zoom, in the viewer', () => {
  async function mount() {
    const onZoomChange = jest.fn();
    await render(
      <ZoomableImage
        uri="http://127.0.0.1:4011/a.jpg"
        label="Look 1"
        active
        onZoomChange={onZoomChange}
        onDismiss={jest.fn()}
      />,
    );
    const frame = screen.getByTestId('zoom-image-Look 1').parent!;
    await fireEvent(frame, 'layout', { nativeEvent: { layout: { width: 300, height: 400 } } });
    return { onZoomChange, frame };
  }
  const touch = (x: number, y: number) => ({
    identifier: 0,
    pageX: x,
    pageY: y,
    locationX: x,
    locationY: y,
  });
  /** A finger down and up at once, the way the phone reports a tap. */
  const tap = async (frame: ReturnType<typeof screen.getByTestId>, x = 100, y = 100) => {
    await send(frame, 'touchStart', { nativeEvent: { touches: [touch(x, y)] } } as never);
    await send(frame, 'touchEnd', {
      nativeEvent: { touches: [], changedTouches: [touch(x, y)] },
    } as never);
  };

  it('zooms in on a double tap, and back out on the next', async () => {
    const { onZoomChange, frame } = await mount();
    await tap(frame);
    await tap(frame);
    expect(onZoomChange).toHaveBeenLastCalledWith(true);

    await tap(frame);
    await tap(frame);
    expect(onZoomChange).toHaveBeenLastCalledWith(false);
  });

  it('does nothing for a single tap', async () => {
    const { onZoomChange, frame } = await mount();
    await tap(frame);
    await act(async () => void jest.advanceTimersByTime(1000));
    expect(onZoomChange).not.toHaveBeenCalled();
  });

  it('does not take a drag for a tap', async () => {
    const { onZoomChange, frame } = await mount();
    for (let i = 0; i < 2; i++) {
      await send(frame, 'touchStart', { nativeEvent: { touches: [touch(100, 100)] } } as never);
      await send(frame, 'touchEnd', {
        nativeEvent: { touches: [], changedTouches: [touch(100, 220)] },
      } as never);
    }
    expect(onZoomChange).not.toHaveBeenCalled();
  });

  it('has no touchable around it: a parent that holds the touch keeps the pinch, pan and swipe down from the picture', async () => {
    const { frame } = await mount();
    for (let node = frame.parent; node; node = node.parent) {
      expect(node.props.onStartShouldSetResponder).toBeUndefined();
      expect(node.props.onResponderGrant).toBeUndefined();
    }
  });
});
