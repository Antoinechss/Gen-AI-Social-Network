import { act, fireEvent, render, screen } from '@testing-library/react-native';

import SpawnFlowScreen from '@/app/spawn-flow';
import {
  createTestQueryClient,
  mockFetch,
  problem,
  resetAuth,
  route,
  userSession,
  wrapperFor,
  type RecordedRequest,
} from '@/test/utils';

jest.mock('expo-router', () => ({ router: { dismissAll: jest.fn() } }));
jest.mock('react-native-safe-area-context', () => ({
  SafeAreaProvider: ({ children }: { children: React.ReactNode }) => children,
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

const ME = {
  id: '3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718',
  username: 'sam_eats',
  created_at: '2026-11-02T09:14:00Z',
};
const WATCHER = { ...ME, is_spawner: false, spawns_left: 0 };
const SPAWNER = { ...ME, is_spawner: true, spawns_left: 1 };
const USED = { ...ME, is_spawner: true, spawns_left: 0 };

/** `GET /me` answers `me.current`; a code redeems to a spawner unless `refusal` is set. */
function fakeApi(start: object) {
  const state = {
    me: start as object,
    refusal: null as null | ReturnType<typeof problem>,
  };
  const { requests } = mockFetch((req: RecordedRequest) => {
    switch (route(req)) {
      case 'GET /me':
        return { body: state.me };
      case 'POST /me/spawner-code':
        if (state.refusal) return state.refusal;
        state.me = SPAWNER;
        return { body: SPAWNER };
      default:
        return { status: 404, body: undefined };
    }
  });
  return { state, requests };
}

beforeEach(() => {
  jest.clearAllMocks();
  jest.useFakeTimers();
  resetAuth(userSession);
});
afterEach(() => jest.useRealTimers());

async function open() {
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <SpawnFlowScreen />
    </Wrapper>,
  );
  await act(async () => void (await jest.advanceTimersByTimeAsync(0)));
}

const enter = (text: string) => fireEvent.changeText(screen.getByLabelText('Tester code'), text);
const unlock = () => fireEvent.press(screen.getByRole('button', { name: 'Unlock spawning' }));

it('asks a watcher for the tester code, and says spawning is invite-only', async () => {
  fakeApi(WATCHER);
  await open();
  expect(screen.getByText(/invite-only/i)).toBeTruthy();
  expect(screen.getByText(/still watch, like and comment/i)).toBeTruthy();
  expect(screen.getByLabelText('Tester code')).toBeTruthy();
  expect(screen.queryByRole('button', { name: 'Create my genial' })).toBeNull();
});

it('shows the form to someone who can already spawn', async () => {
  fakeApi(SPAWNER);
  await open();
  expect(screen.queryByLabelText('Tester code')).toBeNull();
  expect(screen.getByRole('button', { name: 'Create my genial' })).toBeTruthy();
});

it('says so when the genial is already used, and shows no form', async () => {
  fakeApi(USED);
  await open();
  expect(screen.getByText(/already spawned your genial/i)).toBeTruthy();
  expect(screen.queryByRole('button', { name: 'Create my genial' })).toBeNull();
});

it('unlocks the form once the code is accepted', async () => {
  const { requests } = fakeApi(WATCHER);
  await open();
  expect(screen.getByRole('button', { name: 'Unlock spawning' }).props.accessibilityState).toEqual(
    expect.objectContaining({ disabled: true }),
  );
  await enter(' gnl-7kq2-x9d4 ');
  await unlock();
  await act(async () => void (await jest.advanceTimersByTimeAsync(0)));
  const sent = requests.find((r) => r.path === '/me/spawner-code');
  expect(sent?.body).toEqual({ code: 'gnl-7kq2-x9d4' });
  expect(screen.getByRole('button', { name: 'Create my genial' })).toBeTruthy();
  expect(screen.queryByLabelText('Tester code')).toBeNull();
});

it.each([
  ['spawner_code_invalid', 422, /doesn.t work/],
  ['spawner_code_revoked', 422, /withdrawn/],
  ['spawner_code_used', 409, /already used/],
  ['already_spawner', 409, /already spawn/],
  ['rate_limited', 429, /Too many wrong codes/],
])('says why a code was refused: %s', async (code, status, text) => {
  const { state } = fakeApi(WATCHER);
  state.refusal = problem(status, code);
  await open();
  await enter('GNL-AAAA-BBBB');
  await unlock();
  await act(async () => void (await jest.advanceTimersByTimeAsync(0)));
  expect(screen.getByRole('alert')).toHaveTextContent(text);
  expect(screen.getByLabelText('Tester code')).toBeTruthy();
});
