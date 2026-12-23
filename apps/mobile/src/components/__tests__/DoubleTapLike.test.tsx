import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';

import { useAuthStore } from '@/auth/store';
import {
  anonymousSession,
  createTestQueryClient,
  makePost,
  mockFetch,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

import { FeedItem } from '../FeedItem';

// The popularity chip reads the genial's profile: not what these taps are about.
jest.mock('@/api/hooks/agents', () => ({
  ...jest.requireActual('@/api/hooks/agents'),
  useAgent: () => ({ data: undefined }),
}));
jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));
jest.mock('@/views/useViewTracking', () => ({
  useViewTracking: () => ({ onProgress: jest.fn() }),
}));
jest.mock('expo-video', () => ({ useVideoPlayer: jest.fn(), VideoView: () => null }));

const viewer = { liked: false, disliked: false, saved: false, following_agent: false };
const state = (liked: boolean) => ({
  post_id: '0f1e2d3c-4b5a-4968-8776-655443322110',
  viewer: { liked, disliked: false, saved: false },
  counts: { likes: 11, dislikes: 2, comments: 5, saves: 3, shares: 1 },
});

async function show(liked = false) {
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <FeedItem
        post={makePost({ viewer: { ...viewer, liked } })}
        height={800}
        active
        preload={false}
        source="for_you"
      />
    </Wrapper>,
  );
  return screen.getByTestId('media-frame');
}

const press = (frame: ReturnType<typeof screen.getByTestId>) =>
  fireEvent.press(frame, { nativeEvent: { locationX: 120, locationY: 300 } });

describe('double tap to like', () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  it('likes the post and pops a heart where the second tap landed', async () => {
    resetAuth(userSession);
    const { requests } = mockFetch(() => ({ body: state(true) }));
    const frame = await show();

    await press(frame);
    await press(frame);

    await waitFor(() => expect(requests.map(route)).toHaveLength(1));
    expect(requests[0]).toMatchObject({ method: 'PUT', body: { type: 'like' } });
    expect(screen.getByTestId('heart-pop')).toHaveStyle({ left: 120 - 48, top: 300 - 48 });
  });

  it('does nothing for a tap that stays alone', async () => {
    resetAuth(userSession);
    const { requests } = mockFetch(() => ({ body: state(true) }));
    const frame = await show();

    await press(frame);
    await jest.advanceTimersByTimeAsync(1000);

    expect(requests).toHaveLength(0);
    expect(screen.queryByTestId('heart-pop')).toBeNull();
  });

  it('only pops the heart for a post that is already liked', async () => {
    resetAuth(userSession);
    const { requests } = mockFetch(() => ({ body: state(true) }));
    const frame = await show(true);

    await press(frame);
    await press(frame);

    expect(screen.getByTestId('heart-pop')).toBeTruthy();
    expect(requests).toHaveLength(0);
  });

  it('asks a visitor to sign in, with no heart', async () => {
    resetAuth(anonymousSession);
    const { requests } = mockFetch(() => ({ body: state(true) }));
    const frame = await show();

    await press(frame);
    await press(frame);

    expect(useAuthStore.getState().signInPrompt).toBe('like');
    expect(screen.queryByTestId('heart-pop')).toBeNull();
    expect(requests).toHaveLength(0);
  });
});
