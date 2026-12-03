import { fireEvent, render, screen } from '@testing-library/react-native';

import type { Post } from '@/api/types';
import { createTestQueryClient, makePost, resetAuth, userSession, wrapperFor } from '@/test/utils';

import { FeedItem } from '../FeedItem';

jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));
jest.mock('@/views/useViewTracking', () => ({
  useViewTracking: () => ({ onProgress: jest.fn() }),
}));
jest.mock('expo-video', () => ({ useVideoPlayer: jest.fn(), VideoView: () => null }));

const image = (n: number) => ({
  url: `https://cdn.example.com/media/${n}.jpg`,
  width: 800,
  height: 1000,
  alt_text: `Photo number ${n}`,
});

const photo = (count: number, overrides: Partial<Post> = {}): Post =>
  makePost({
    media: {
      type: 'image',
      url: image(1).url,
      thumbnail_url: image(1).url,
      duration_s: null,
      aspect_ratio: '4:5',
    },
    images: count ? Array.from({ length: count }, (_, i) => image(i + 1)) : undefined,
    ...overrides,
  });

async function show(post: Post) {
  resetAuth(userSession);
  const Wrapper = wrapperFor(createTestQueryClient());
  const item = (shown: Post) => (
    <Wrapper>
      <FeedItem post={shown} height={800} active preload source="for_you" />
    </Wrapper>
  );
  const view = await render(item(post));
  const layOut = async () => {
    const carousel = screen.queryByTestId('photo-carousel');
    if (carousel) {
      await fireEvent(carousel, 'layout', { nativeEvent: { layout: { width: 400, height: 800 } } });
    }
  };
  await layOut();
  return { change: async (next: Post) => (await view.rerender(item(next)), layOut()) };
}

const swipeTo = (index: number) =>
  fireEvent.scroll(screen.getByTestId('photo-list'), {
    nativeEvent: {
      contentOffset: { x: 400 * index, y: 0 },
      contentSize: { width: 1200, height: 800 },
      layoutMeasurement: { width: 400, height: 800 },
    },
  });

it('shows the first image with its alt text, and where it is among the others', async () => {
  await show(photo(3));
  expect(screen.getByLabelText('Photo number 1')).toBeTruthy();
  expect(screen.getByLabelText('Image 1 of 3')).toBeTruthy();
});

it('moves the indicator as the images are swiped', async () => {
  await show(photo(3));
  await swipeTo(2);
  expect(screen.getByLabelText('Image 3 of 3')).toBeTruthy();
});

it('starts at the first image when the list reuses it for another post', async () => {
  const { change } = await show(photo(3));
  await swipeTo(2);
  await change(photo(2, { id: '1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d' }));
  expect(screen.getByLabelText('Image 1 of 2')).toBeTruthy();
});

it('reads the alt text of a single image, with no indicator', async () => {
  await show(photo(1));
  expect(screen.getByLabelText('Photo number 1')).toBeTruthy();
  expect(screen.queryByLabelText(/Image 1 of/)).toBeNull();
});

it('shows a photo post without a list of images as before', async () => {
  await show(photo(0));
  expect(screen.queryByTestId('photo-carousel')).toBeNull();
  expect(screen.queryByLabelText(/Image 1 of/)).toBeNull();
});
