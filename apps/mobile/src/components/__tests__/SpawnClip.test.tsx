import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { router } from 'expo-router';
import { File, Paths } from 'expo-file-system';
import { getAnimatedStyle } from 'react-native-reanimated';

import { POLL_MS } from '@/api/hooks/spawn';
import SpawnFlowScreen from '@/app/spawn-flow';
import { saveActiveSpawn } from '@/lib/spawn/activeSpawn';
import { setPushProvider } from '@/lib/push/provider';
import { usePrefersReducedMotion } from '@/theme/motion';
import {
  clip,
  CLIPS,
  clipsReady,
  fakeClipApi,
  LOOKS,
  makingClip,
  pickingLook,
  SPAWN,
} from '@/test/clipSpawn';
import {
  createTestQueryClient,
  problem,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

interface FakePlayer {
  source: string;
  loop?: boolean;
  muted?: boolean;
  play: jest.Mock;
  pause: jest.Mock;
  replay: jest.Mock;
}
const mockPlayers: FakePlayer[] = [];
const mockListeners: Record<string, (event?: unknown) => void> = {};
let mockFocused = true;
jest.mock('expo-router', () => ({
  router: { dismissAll: jest.fn(), back: jest.fn(), replace: jest.fn(), canGoBack: () => true },
  useNavigation: () => ({ setOptions: jest.fn() }),
  useIsFocused: () => mockFocused,
}));
jest.mock('expo-video', () => {
  const { useMemo } = jest.requireActual<typeof import('react')>('react');
  return {
    useVideoPlayer: (source: string, setup: (player: FakePlayer) => void) =>
      useMemo(() => {
        const player = { source, play: jest.fn(), pause: jest.fn(), replay: jest.fn() };
        setup(player);
        mockPlayers.push(player);
        return player;
        // `setup` runs once for each player, as the real hook's does.
        // eslint-disable-next-line react-hooks/exhaustive-deps
      }, [source]),
    VideoView: () => null,
  };
});
jest.mock('react-native-safe-area-context', () => ({
  ...jest.requireActual('react-native-safe-area-context'),
  SafeAreaProvider: ({ children }: { children: React.ReactNode }) => children,
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));
jest.mock('expo', () => ({
  ...jest.requireActual('expo'),
  useEventListener: (_emitter: unknown, event: string, listener: () => void) => {
    mockListeners[event] = listener;
  },
}));
jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => false) }));

const userId = userSession.kind === 'user' ? userSession.user.id : '';
const wait = (ms: number) => act(async () => void (await jest.advanceTimersByTimeAsync(ms)));
const press = (name: string) => fireEvent.press(screen.getByRole('button', { name }));
const pictureUri = () =>
  ([screen.getByTestId('stage-look').props.source].flat() as { uri: string }[])[0]!.uri;
// Reanimated's test helper, which its types declare as taking nothing.
const styleOf = getAnimatedStyle as unknown as (element: unknown) => {
  transform: { scale: number }[];
};
const lookScale = () => styleOf(screen.getByTestId('stage-look-motion')).transform[0]!.scale;
const keptFile = () => new File(Paths.cache, `spawn-look-${LOOKS[1]}.jpg`);

async function open() {
  await saveActiveSpawn(userId, SPAWN);
  const Wrapper = wrapperFor(createTestQueryClient());
  const view = await render(
    <Wrapper>
      <SpawnFlowScreen />
    </Wrapper>,
  );
  await wait(0);
  return view;
}

async function useSecondLook() {
  await press('Look 2');
  await press('Choose look 2');
  await press('Use this look');
  await wait(0);
}

beforeEach(() => {
  jest.clearAllMocks();
  jest.useFakeTimers();
  mockPlayers.length = 0;
  mockFocused = true;
  jest.mocked(usePrefersReducedMotion).mockReturnValue(false);
  resetAuth(userSession);
  setPushProvider(null);
});
afterEach(() => jest.useRealTimers());

describe('picking the look of a clip spawn', () => {
  it('asks for the look alone, and says it is final', async () => {
    fakeClipApi();
    await open();
    expect(screen.getByRole('header', { name: 'Pick Mochi’s look' })).toBeTruthy();
    expect(screen.queryByRole('radio')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Try new voices' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Use this look' })).toBeDisabled();
    expect(screen.getByText('The look is final once you use it.')).toBeTruthy();
    expect(screen.getByText('2 tries left.')).toBeTruthy();
  });

  it('sends the look, then shows it full screen while the voice is made', async () => {
    const { requests } = fakeClipApi();
    await open();
    await useSecondLook();
    const put = requests.find((r) => route(r) === `PUT /spawn/genials/${SPAWN}/look`);
    expect(put?.body).toEqual({ look_id: LOOKS[1] });
    expect(screen.getByRole('header', { name: 'Giving Mochi a voice…' })).toBeTruthy();
    expect(screen.getByText('You can leave and come back.')).toBeTruthy();
    expect(pictureUri()).toBe('http://127.0.0.1:4011/look-1.jpg');
    expect(screen.getByText('AI-generated')).toBeTruthy();
    expect(keptFile().exists).toBe(true);
  });

  it('stays on the looks and says why when the pick is refused', async () => {
    const { server } = fakeClipApi();
    server.refuse = problem(409, 'spawn_expired');
    await open();
    await useSecondLook();
    expect(screen.getByText('This spawn expired. Start again.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Use this look' })).toBeTruthy();
  });
});

describe('waiting for the clip', () => {
  it('shows the kept copy of the look after leaving and coming back', async () => {
    await keptFile().write('a picture');
    fakeClipApi(makingClip());
    await open();
    expect(pictureUri()).toBe(keptFile().uri);
  });

  it('waits without a picture when there is no copy of it', async () => {
    fakeClipApi(makingClip());
    await open();
    expect(screen.queryByTestId('stage-look')).toBeNull();
    expect(screen.getByRole('header', { name: 'Giving Mochi a voice…' })).toBeTruthy();
  });

  it('says when spawning is paused', async () => {
    fakeClipApi(makingClip({ step: 'paused' }));
    await open();
    expect(screen.getByText('Spawning is paused for a moment. It will finish soon.')).toBeTruthy();
  });

  it('can be left', async () => {
    fakeClipApi(makingClip());
    await open();
    await press('Close');
    expect(router.back).toHaveBeenCalled();
  });

  it('brings the look closer, but not under reduced motion', async () => {
    await keptFile().write('a picture');
    fakeClipApi(makingClip());
    jest.mocked(usePrefersReducedMotion).mockReturnValue(true);
    await open();
    await wait(6000);
    expect(lookScale()).toBe(1);
    await screen.unmount();

    jest.mocked(usePrefersReducedMotion).mockReturnValue(false);
    await open();
    await wait(6000);
    expect(lookScale()).toBeGreaterThan(1);
  });

  it('keeps the look up while the genial is set up', async () => {
    await keptFile().write('a picture');
    fakeClipApi(makingClip({ status: 'spawning', step: 'setting_up', ticket: 'consumed' }));
    await open();
    expect(screen.getByRole('header', { name: 'Setting up Mochi…' })).toBeTruthy();
    expect(screen.getByText('Setting everything up…')).toBeTruthy();
  });

  it('shows the looks as the stage being made before the pick', async () => {
    fakeClipApi(pickingLook({ status: 'creating', step: 'drawing_looks', looks: [] }));
    await open();
    expect(screen.getByLabelText('Step 1 of 4: Looks')).toBeTruthy();
  });

  it('forgets the copy once the spawn is over', async () => {
    await keptFile().write('a picture');
    const { server } = fakeClipApi(makingClip());
    await open();
    server.current = makingClip({ status: 'failed', step: null, failure_reason: 'timed_out' });
    await wait(POLL_MS);
    await wait(0);
    expect(keptFile().exists).toBe(false);
  });
});

const playing = () => mockPlayers.at(-1)!;
const emit = (event: string, payload?: unknown) =>
  act(async () => void mockListeners[event]!(payload));
const choiceOf = (requests: { body?: unknown; method: string; path: string }[]) =>
  requests.find((r) => route(r as never) === `PUT /spawn/genials/${SPAWN}/choice`)?.body;

describe('hearing the genial', () => {
  it('plays the clip out loud, once, under their name', async () => {
    fakeClipApi(clipsReady([clip(0)]));
    await open();
    expect(playing().source).toBe('http://127.0.0.1:4011/clip-0.mp4');
    expect(playing().loop).toBe(false);
    expect(playing().muted).toBe(false);
    expect(playing().play).toHaveBeenCalled();
    expect(screen.getByRole('header', { name: 'Mochi' })).toBeTruthy();
    expect(screen.getByText('AI-generated')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Replay' })).toBeNull();
    expect(screen.queryByRole('radio')).toBeNull(); // one clip: nothing to compare
  });

  it('offers a replay once it has played', async () => {
    fakeClipApi(clipsReady([clip(0)]));
    await open();
    await emit('playToEnd');
    await press('Replay');
    expect(playing().replay).toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: 'Replay' })).toBeNull();
    expect(mockPlayers).toHaveLength(1);
  });

  it('stops while another screen is in front', async () => {
    fakeClipApi(clipsReady([clip(0)]));
    mockFocused = false;
    await open();
    expect(playing().play).not.toHaveBeenCalled();
    expect(playing().pause).toHaveBeenCalled();
  });

  it('keeps playing the same link when the spawn is read again', async () => {
    const { server } = fakeClipApi(clipsReady([clip(0)]));
    await open();
    server.current = clipsReady([{ ...clip(0), video_url: 'http://127.0.0.1:4011/newer.mp4' }]);
    await wait(8 * 60 * 1000);
    expect(mockPlayers).toHaveLength(1);
  });

  it('takes the newer link when the first one stops working', async () => {
    const { server } = fakeClipApi(clipsReady([clip(0)]));
    await open();
    server.current = clipsReady([{ ...clip(0), video_url: 'http://127.0.0.1:4011/newer.mp4' }]);
    await wait(8 * 60 * 1000);
    await emit('statusChange', { status: 'error' });
    expect(playing().source).toBe('http://127.0.0.1:4011/newer.mp4');
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('says a clip cannot be played, and tries again', async () => {
    const { requests } = fakeClipApi(clipsReady([clip(0)]));
    await open();
    await emit('statusChange', { status: 'error' });
    expect(screen.getByText('This clip can’t be played right now.')).toBeTruthy();
    const reads = requests.length;
    await press('Try again');
    await wait(0);
    expect(requests.length).toBeGreaterThan(reads);
    expect(mockPlayers).toHaveLength(2);
    expect(screen.queryByText('This clip can’t be played right now.')).toBeNull();
  });
});

describe('keeping a voice', () => {
  it('keeps it with the picked look', async () => {
    const { requests } = fakeClipApi(clipsReady([clip(0)]));
    await open();
    await press('Keep this voice');
    await wait(0);
    expect(choiceOf(requests)).toEqual({ look_id: LOOKS[1], voice_id: CLIPS[0] });
    expect(screen.getByRole('header', { name: 'Setting up Mochi…' })).toBeTruthy();
  });

  it('asks for a new one, plays it, and keeps the earlier ones to compare', async () => {
    const { server, requests } = fakeClipApi(clipsReady([clip(0)]));
    await open();
    await press('New voice (2 tries left)');
    await wait(0);
    expect(screen.getByRole('header', { name: 'Giving Mochi a voice…' })).toBeTruthy();
    server.current = clipsReady([clip(0), clip(1)], { new_voices_left: 1 });
    await wait(POLL_MS);
    expect(playing().source).toBe('http://127.0.0.1:4011/clip-1.mp4');
    expect(screen.getByRole('radio', { name: 'Clip 2' })).toBeSelected();
    expect(screen.getByRole('button', { name: 'New voice (1 try left)' })).toBeTruthy();
    expect(screen.queryByText(/couldn’t make a new voice/)).toBeNull();
    await fireEvent.press(screen.getByRole('radio', { name: 'Clip 1' }));
    expect(playing().source).toBe('http://127.0.0.1:4011/clip-0.mp4');
    await press('Keep this voice');
    await wait(0);
    expect(choiceOf(requests)).toEqual({ look_id: LOOKS[1], voice_id: CLIPS[0] });
  });

  it('cannot keep a clip with too little speech, and offers a new voice', async () => {
    fakeClipApi(clipsReady([clip(0, false)]));
    await open();
    expect(
      screen.getByText('This clip can’t be kept: there isn’t enough speech in it.'),
    ).toBeTruthy();
    expect(screen.queryByText(/keep another one/)).toBeNull();
    expect(screen.queryByRole('button', { name: 'Keep this voice' })).toBeNull();
    expect(screen.getByRole('button', { name: 'New voice (2 tries left)' })).toBeTruthy();
  });

  it('still keeps an earlier clip when the new one has too little speech', async () => {
    fakeClipApi(clipsReady([clip(0), clip(1, false)], { new_voices_left: 0 }));
    await open();
    expect(screen.queryByRole('button', { name: 'Keep this voice' })).toBeNull();
    expect(screen.getByText(/You can keep another one\./)).toBeTruthy();
    expect(screen.getByText('No new voices left.')).toBeTruthy();
    expect(screen.queryByRole('button', { name: /^New voice/ })).toBeNull();
    await fireEvent.press(screen.getByRole('radio', { name: 'Clip 1' }));
    expect(screen.getByRole('button', { name: 'Keep this voice' })).toBeTruthy();
    expect(screen.getByRole('radio', { name: 'Clip 2, can’t be kept' })).toBeTruthy();
  });

  it('says when a new voice could not be made', async () => {
    const { server } = fakeClipApi(clipsReady([clip(0)]));
    await open();
    await press('New voice (2 tries left)');
    await wait(0);
    server.current = clipsReady([clip(0)], { new_voices_left: 1 });
    await wait(POLL_MS);
    expect(
      screen.getByText(
        'We couldn’t make a new voice this time. Your earlier clips are still here.',
      ),
    ).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Keep this voice' })).toBeTruthy();
  });

  it('says why a voice was not kept', async () => {
    const { server } = fakeClipApi(clipsReady([clip(0)]));
    server.refuse = problem(409, 'spawn_expired');
    await open();
    await press('Keep this voice');
    await wait(0);
    expect(screen.getByText('This spawn expired. Start again.')).toBeTruthy();
  });
});

describe('a clip spawn that ends', () => {
  it('says no voice could be kept, and that the spawn was not used', async () => {
    fakeClipApi(
      clipsReady([], {
        status: 'failed',
        failure_reason: 'provider_error',
        ticket: 'refunded',
        new_voices_left: 0,
      }),
    );
    await open();
    expect(screen.getByText('We couldn’t get a voice for Mochi that could be kept.')).toBeTruthy();
    expect(screen.getByText('Your spawn wasn’t used.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Start again' })).toBeTruthy();
  });

  it('keeps the general words for another failure', async () => {
    fakeClipApi(
      pickingLook({ status: 'failed', failure_reason: 'looks_failed', ticket: 'refunded' }),
    );
    await open();
    expect(screen.getByText(/couldn’t draw looks that fit/)).toBeTruthy();
    expect(screen.getByText('Your spawn wasn’t used.')).toBeTruthy();
  });

  it('says an expired spawn was not used', async () => {
    fakeClipApi(pickingLook({ status: 'expired', ticket: 'released' }));
    await open();
    expect(screen.getByText('Mochi wasn’t picked in time, so this spawn expired.')).toBeTruthy();
    expect(screen.getByText('Your spawn wasn’t used.')).toBeTruthy();
  });
});
