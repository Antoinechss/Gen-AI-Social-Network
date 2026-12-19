import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { router, useLocalSearchParams } from 'expo-router';

import FilmingScreen from '@/app/filming';
import type { Nudge } from '@/api/types';
import {
  createTestQueryClient,
  mockFetch,
  problem,
  resetAuth,
  userSession,
  wrapperFor,
} from '@/test/utils';

jest.mock('expo-router', () => ({
  router: { push: jest.fn(), back: jest.fn(), replace: jest.fn() },
  useLocalSearchParams: jest.fn(),
  useIsFocused: () => true,
}));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));
jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: () => true }));

const POST = '7c1e4b52-9a0d-4f63-8d21-5b6e7f809a1b';
const nudge = (state: Nudge['state'], over: Partial<Nudge> = {}): Nudge => ({
  id: 'n-1',
  text: 'Meets an old friend.',
  state,
  post_id: null,
  created_at: '2026-12-19T10:00:00Z',
  ...over,
});

/** The server's answer, changed by a test as the nudge moves along. */
let items: Nudge[] = [];
let missing = false;

async function open(params: Record<string, string>) {
  jest.mocked(useLocalSearchParams).mockReturnValue(params);
  resetAuth(userSession);
  const calls = mockFetch(() => (missing ? problem(404, 'not_found') : { body: { items } }));
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <FilmingScreen />
    </Wrapper>,
  );
  return calls.requests;
}

const PARAMS = { name: 'Mochi', handle: 'mochi_tea', nudgeId: 'n-1' };
const wait = (ms: number) => act(async () => void (await jest.advanceTimersByTimeAsync(ms)));

beforeEach(() => {
  jest.clearAllMocks();
  jest.useFakeTimers();
  items = [];
  missing = false;
});
afterEach(() => jest.useRealTimers());

it.each([
  ['sent', 'Your idea is waiting', 'Step 1 of 3: Sent'],
  ['taken', 'Mochi is working on your idea…', 'Step 2 of 3: Filming'],
  ['filming', 'Your idea is being filmed…', 'Step 2 of 3: Filming'],
] as const)('shows a nudge that is %s', async (state, title, step) => {
  items = [nudge('sent', { id: 'other' }), nudge(state)];
  await open(PARAMS);
  await wait(0);
  expect(screen.getByRole('header', { name: title })).toBeTruthy();
  expect(screen.getByLabelText(step)).toBeTruthy();
  expect(screen.queryByRole('button', { name: 'See the post' })).toBeNull();
});

it('asks again every 30 seconds, until the post is out', async () => {
  items = [nudge('filming')];
  const requests = await open(PARAMS);
  await wait(0);
  expect(requests).toHaveLength(1);

  // It can go back to waiting: that post didn't make it.
  items = [nudge('sent')];
  await wait(30_000);
  expect(screen.getByRole('header', { name: 'Your idea is waiting' })).toBeTruthy();

  items = [nudge('posted', { post_id: POST })];
  await wait(30_000);
  expect(screen.getByRole('header', { name: 'Mochi posted your idea' })).toBeTruthy();
  expect(screen.getByLabelText('All 3 steps done: Posted')).toBeTruthy();
  await wait(120_000);
  expect(requests).toHaveLength(3);

  await fireEvent.press(screen.getByRole('button', { name: 'See the post' }));
  expect(router.replace).toHaveBeenCalledWith({
    pathname: '/posts/[postId]',
    params: { postId: POST },
  });
});

it('shows a posted nudge whose post is gone, without the button', async () => {
  items = [nudge('posted')];
  await open(PARAMS);
  await wait(0);
  expect(screen.getByRole('header', { name: 'Mochi posted your idea' })).toBeTruthy();
  expect(screen.queryByRole('button', { name: 'See the post' })).toBeNull();
});

it('says a dropped one won’t be filmed, with no steps', async () => {
  items = [nudge('dropped')];
  await open(PARAMS);
  await wait(0);
  expect(screen.getByRole('header', { name: 'This one won’t be filmed.' })).toBeTruthy();
  expect(screen.queryByRole('progressbar')).toBeNull();
});

it('keeps the first screen on a server that doesn’t tell yet', async () => {
  missing = true;
  const requests = await open(PARAMS);
  await wait(120_000);
  expect(screen.getByRole('header', { name: 'Your idea is being filmed…' })).toBeTruthy();
  expect(screen.getByText('Mochi takes it into account in the next days.')).toBeTruthy();
  expect(requests).toHaveLength(1);
});
