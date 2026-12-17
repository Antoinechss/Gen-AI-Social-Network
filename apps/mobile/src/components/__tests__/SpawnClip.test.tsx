import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { router } from 'expo-router';
import { File, Paths } from 'expo-file-system';
import { getAnimatedStyle } from 'react-native-reanimated';

import { POLL_MS } from '@/api/hooks/spawn';
import SpawnFlowScreen from '@/app/spawn-flow';
import { saveActiveSpawn } from '@/lib/spawn/activeSpawn';
import { setPushProvider } from '@/lib/push/provider';
import { usePrefersReducedMotion } from '@/theme/motion';
import { fakeClipApi, LOOKS, makingClip, pickingLook, SPAWN } from '@/test/clipSpawn';
import {
  createTestQueryClient,
  problem,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

jest.mock('expo-router', () => ({
  router: { dismissAll: jest.fn(), back: jest.fn(), replace: jest.fn(), canGoBack: () => true },
  useNavigation: () => ({ setOptions: jest.fn() }),
}));
jest.mock('expo-video', () => ({
  useVideoPlayer: () => ({ play: jest.fn(), pause: jest.fn(), replay: jest.fn() }),
  VideoView: () => null,
}));
jest.mock('react-native-safe-area-context', () => ({
  ...jest.requireActual('react-native-safe-area-context'),
  SafeAreaProvider: ({ children }: { children: React.ReactNode }) => children,
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));
jest.mock('expo', () => ({ ...jest.requireActual('expo'), useEventListener: jest.fn() }));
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

  it('has two steps before the pick: the voice comes later', async () => {
    fakeClipApi(pickingLook({ status: 'creating', step: 'drawing_looks', looks: [] }));
    await open();
    expect(screen.getByLabelText('Step 2 of 2')).toBeTruthy();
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
