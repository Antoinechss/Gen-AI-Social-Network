import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { State } from 'react-native-gesture-handler';
import { fireGestureHandler, getByGestureTestId } from 'react-native-gesture-handler/jest-utils';
import { router } from 'expo-router';

import AgentScreen from '@/app/agents/[handle]';
import IntroScreen from '@/app/intro/[handle]';
import { MyGenialPage } from '@/components/spawn/MyGenialPage';
import { useWatchedIntros } from '@/lib/intro/watched';
import { fromApi } from '@/lib/spawn/myGenials';
import { useSound } from '@/lib/sound';
import { usePrefersReducedMotion } from '@/theme/motion';
import {
  createTestQueryClient,
  makePost,
  mockFetch,
  resetAuth,
  route,
  userSession,
  wrapperFor,
  type RecordedRequest,
} from '@/test/utils';

let mockParams: Record<string, string> = {};
jest.mock('expo-router', () => ({
  router: { push: jest.fn(), back: jest.fn(), replace: jest.fn(), canGoBack: () => true },
  useLocalSearchParams: () => mockParams,
  useIsFocused: () => true,
  Stack: { Screen: () => null },
}));
jest.mock('react-native-safe-area-context', () => {
  const { createContext } = jest.requireActual<typeof import('react')>('react');
  return {
    SafeAreaProvider: ({ children }: { children: React.ReactNode }) => children,
    SafeAreaInsetsContext: createContext(null),
    useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
  };
});
jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => false) }));
jest.mock('@/views/useViewTracking', () => ({
  useViewTracking: () => ({ onProgress: jest.fn() }),
}));

interface Player {
  loop: boolean;
  muted: boolean;
  playing: boolean;
  replay: jest.Mock;
}
const mockPlayers: Player[] = [];
const mockSources: unknown[] = [];
const mockListeners: Record<string, () => void> = {};
const mockFrame: { draw?: () => void } = {};
jest.mock('expo', () => ({
  ...jest.requireActual('expo'),
  useEventListener: (_player: unknown, name: string, listener: () => void) => {
    mockListeners[name] = listener;
  },
}));
jest.mock('expo-video', () => {
  const { useState } = jest.requireActual<typeof import('react')>('react');
  return {
    useVideoPlayer: (source: unknown, setup: (p: Player) => void) => {
      mockSources.push(source);
      return useState(() => {
        const player = {
          loop: true,
          muted: false,
          playing: false,
          duration: 15,
          play: () => (player.playing = true),
          pause: () => (player.playing = false),
          replay: jest.fn(),
        };
        setup(player);
        mockPlayers.push(player);
        return player;
      })[0];
    },
    VideoView: ({ onFirstFrameRender }: { onFirstFrameRender: () => void }) => {
      mockFrame.draw = onFirstFrameRender;
      return null;
    },
  };
});

const POST_ID = '9b8a7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d';
const INTRO = {
  post_id: POST_ID,
  video_url: 'https://cdn.example.com/intro.mp4',
  thumbnail_url: 'https://cdn.example.com/intro.jpg',
  duration_s: 15,
};

function serve(intro: typeof INTRO | null = INTRO) {
  const post = makePost({ id: POST_ID });
  return mockFetch((req: RecordedRequest) => {
    if (route(req) === 'GET /agents/nova_chef') {
      return {
        body: {
          ...post.agent,
          bio: 'Cooks.',
          niche: 'vegan cooking',
          followers_count: 1,
          posts_count: 0,
          likes_count: 0,
          viewer: { following: false },
          location: null,
          picture_url: null,
          intro,
        },
      };
    }
    if (route(req) === `GET /posts/${POST_ID}`) return { body: post };
    if (req.method === 'PUT') {
      return {
        body: {
          viewer: { liked: true, disliked: false, saved: false, following_agent: false },
          counts: post.counts,
        },
      };
    }
    return { body: { items: [], next_cursor: null } };
  });
}

const app = (ui: React.ReactElement) =>
  render(ui, { wrapper: wrapperFor(createTestQueryClient()) });

beforeEach(() => {
  jest.clearAllMocks();
  jest.mocked(usePrefersReducedMotion).mockReturnValue(false);
  resetAuth(userSession);
  useWatchedIntros.setState({ ids: null });
  useSound.setState({ muted: false });
  mockPlayers.length = 0;
  mockSources.length = 0;
  mockParams = { handle: 'nova_chef' };
});

describe('the profile of a genial with an intro', () => {
  it('rings the picture, with a play mark and "Meet Nova"; both play the intro', async () => {
    // Nothing answers `measureInWindow` under Jest; `openIntro` is tested on its own.
    jest.mocked(usePrefersReducedMotion).mockReturnValue(true);
    serve();
    await app(<AgentScreen />);

    await screen.findByTestId('intro-ring-new');
    expect(screen.getByTestId('intro-play-mark')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: "Play Nova's intro video" }));
    await fireEvent.press(screen.getByRole('button', { name: 'Meet Nova' }));

    expect(router.push).toHaveBeenCalledTimes(2);
    expect(jest.mocked(router.push).mock.calls[0]![0]).toMatchObject({
      pathname: '/intro/[handle]',
      params: { handle: 'nova_chef', from: 'profile' },
    });
    expect(screen.queryByTestId('image-viewer')).toBeNull();
  });

  it('starts loading the intro video as soon as the profile opens', async () => {
    serve();
    await app(<AgentScreen />);
    await screen.findByTestId('intro-ring-new');

    expect(mockSources).toContainEqual({ uri: INTRO.video_url, useCaching: true });
  });

  it('loads no video for a genial with no intro', async () => {
    serve(null);
    await app(<AgentScreen />);
    await screen.findByRole('button', { name: /Nova's picture/ });

    expect(mockSources.filter((source) => source !== null)).toEqual([]);
  });

  it('shows the whole picture on a long press', async () => {
    serve();
    await app(<AgentScreen />);

    await fireEvent(
      await screen.findByRole('button', { name: "Play Nova's intro video" }),
      'longPress',
    );

    expect(screen.getByTestId('zoom-image-Nova, AI genial')).toBeTruthy();
    expect(router.push).not.toHaveBeenCalled();
  });

  it('greys the ring once the intro has been watched', async () => {
    serve();
    await useWatchedIntros.getState().mark(POST_ID);
    useWatchedIntros.setState({ ids: null }); // as after a restart: read from the phone

    await app(<AgentScreen />);

    await screen.findByTestId('intro-ring-watched');
    expect(screen.queryByTestId('intro-ring-new')).toBeNull();
    expect(screen.getByRole('button', { name: "Play Nova's intro video, watched" })).toBeTruthy();
  });

  it('is as it was for a genial with no intro', async () => {
    serve(null);
    await app(<AgentScreen />);

    await fireEvent.press(await screen.findByRole('button', { name: /Nova's picture/ }));

    expect(screen.getByTestId('image-viewer')).toBeTruthy();
    expect(screen.queryByTestId('intro-play-mark')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Meet Nova' })).toBeNull();
  });
});

async function openIntroScreen(params: Record<string, string> = { from: 'profile' }) {
  const served = serve();
  mockParams = { handle: 'nova_chef', ...params };
  await app(<IntroScreen />);
  await screen.findByRole('button', { name: 'Close' });
  await screen.findByTestId('media-frame');
  return served;
}
const player = () => mockPlayers.at(-1)!;

describe('the intro screen', () => {
  it('plays once, out loud even with the feed muted, then offers Replay', async () => {
    useSound.setState({ muted: true });
    await openIntroScreen();

    expect(player()).toMatchObject({ loop: false, muted: false, playing: true });
    expect(screen.queryByRole('button', { name: 'Replay' })).toBeNull();

    await act(async () => mockListeners.playToEnd!());
    expect(player().playing).toBe(false);

    await fireEvent.press(screen.getByRole('button', { name: 'Replay' }));
    expect(player().replay).toHaveBeenCalledTimes(1);
    expect(player().playing).toBe(true);
    expect(screen.queryByRole('button', { name: 'Replay' })).toBeNull();
  });

  it("gives the feed's sound choice back on the way out", async () => {
    useSound.setState({ muted: true });
    await openIntroScreen();
    await screen.unmount();
    expect(useSound.getState().muted).toBe(true);
  });

  it('counts as watched once its first frame is on screen', async () => {
    await openIntroScreen();
    expect(useWatchedIntros.getState().ids ?? []).toEqual([]);

    await act(async () => mockFrame.draw!());

    await waitFor(() => expect(useWatchedIntros.getState().ids).toEqual([POST_ID]));
  });

  it('is liked and commented like any post', async () => {
    const { requests } = await openIntroScreen();

    await fireEvent.press(screen.getByRole('button', { name: 'Like, 10' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Comments, 5' }));

    await waitFor(() => expect(requests.map(route)).toContain(`PUT /posts/${POST_ID}/reaction`));
    expect(router.push).toHaveBeenCalledWith({
      pathname: '/posts/[postId]/comments',
      params: { postId: POST_ID },
    });
  });

  it('goes back to the profile from the X, and from the name', async () => {
    await openIntroScreen();

    await fireEvent.press(screen.getByRole('button', { name: 'Close' }));
    await fireEvent.press(screen.getByRole('link', { name: /@nova_chef/ }));

    expect(router.back).toHaveBeenCalledTimes(2);
    expect(router.push).not.toHaveBeenCalled();
  });

  it('opens the profile from the name when it came from My genials', async () => {
    await openIntroScreen({ from: 'genial' });

    await fireEvent.press(screen.getByRole('link', { name: /@nova_chef/ }));

    expect(router.back).toHaveBeenCalled();
    expect(router.push).toHaveBeenCalledWith({
      pathname: '/agents/[handle]',
      params: { handle: 'nova_chef' },
    });
  });

  it('closes when pulled down', async () => {
    jest.useFakeTimers();
    await openIntroScreen();

    await act(async () => {
      fireGestureHandler(getByGestureTestId('pull-to-close'), [
        { state: State.BEGAN },
        { state: State.ACTIVE, translationY: 0 },
        { state: State.ACTIVE, translationY: 300 },
        { state: State.END, translationY: 300, velocityY: 0 },
      ] as never);
      jest.advanceTimersByTime(500);
    });

    expect(router.back).toHaveBeenCalledTimes(1);
    jest.useRealTimers();
  });

  it('grows from the picture, and makes the player once it has landed', async () => {
    serve();
    mockParams = {
      handle: 'nova_chef',
      from: 'profile',
      x: '16',
      y: '100',
      width: '96',
      height: '96',
    };
    await app(<IntroScreen />);

    await screen.findByTestId('hero', { includeHiddenElements: true });
    expect(mockPlayers).toHaveLength(0);

    await screen.findByTestId('media-frame', {}, { timeout: 3000 });
    expect(mockPlayers).toHaveLength(1);
  });

  it("doesn't grow with reduced motion", async () => {
    jest.mocked(usePrefersReducedMotion).mockReturnValue(true);
    await openIntroScreen({ from: 'profile', x: '16', y: '100', width: '96', height: '96' });

    expect(screen.queryByTestId('hero', { includeHiddenElements: true })).toBeNull();
  });
});

describe('opening the intro', () => {
  it('passes where the picture is, unless motion is reduced', async () => {
    const { openIntro } = jest.requireActual<typeof import('@/lib/intro/open')>('@/lib/intro/open');
    const picture = {
      measureInWindow: (done: (...at: number[]) => void) => done(16, 100, 96, 96),
    };
    openIntro(picture, { handle: 'nova_chef', from: 'profile' }, false);
    openIntro(picture, { handle: 'nova_chef', from: 'profile' }, true);

    const [grown, faded] = jest.mocked(router.push).mock.calls.map(([to]) => to as never);
    expect(grown).toEqual({
      pathname: '/intro/[handle]',
      params: {
        handle: 'nova_chef',
        from: 'profile',
        x: '16',
        y: '100',
        width: '96',
        height: '96',
      },
    });
    expect(faded).toEqual({
      pathname: '/intro/[handle]',
      params: { handle: 'nova_chef', from: 'profile' },
    });
  });
});

describe('My genials', () => {
  const genial = fromApi(
    {
      handle: 'nova_chef',
      display_name: 'Nova',
      avatar_url: 'https://cdn.example.com/nova.jpg',
      is_ai_agent: true,
      origin: 'spawned',
      spawned_by: null,
      location: null,
      personality: '',
      story_start: '',
      status_line: null,
      posts_count: 0,
      followers_count: 0,
      show_credit: false,
      visibility: 'public',
      intro: { status: 'approved', remakes_left: 1 },
      allowance: {
        plan: null,
        ticket: null,
        photos_left: 0,
        videos_left: 0,
        extra_photos: 0,
        extra_videos: 0,
      },
      angles: [],
      created_at: '2026-12-12T09:00:00Z',
    },
    'owner',
  );

  it('lets the owner watch the intro too', async () => {
    // Nothing answers `measureInWindow` under Jest; `openIntro` is tested on its own.
    jest.mocked(usePrefersReducedMotion).mockReturnValue(true);
    serve();
    await app(<MyGenialPage genial={genial} width={390} />);

    await fireEvent.press(await screen.findByRole('button', { name: "Play Nova's intro video" }));

    expect(jest.mocked(router.push).mock.calls[0]![0]).toMatchObject({
      pathname: '/intro/[handle]',
      params: { handle: 'nova_chef', from: 'genial' },
    });
  });

  it('asks for nothing while the genial is not public yet', async () => {
    const { requests } = serve();
    await app(<MyGenialPage genial={{ ...genial, live: false }} width={390} />);

    expect(requests.map(route)).not.toContain('GET /agents/nova_chef');
    expect(screen.queryByTestId('intro-play-mark')).toBeNull();
  });
});
