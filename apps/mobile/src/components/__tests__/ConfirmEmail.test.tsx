import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';

import MeScreen from '@/app/(tabs)/me';
import AccountsSheet from '@/app/accounts';
import ConfirmEmailScreen from '@/app/confirm-email';
import { useAuthStore } from '@/auth/store';
import {
  createTestQueryClient,
  mockFetch,
  problem,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));
jest.mock('@/views/appViewQueue', () => ({ viewQueue: { flush: jest.fn(async () => undefined) } }));
jest.mock('@/views/appEvents', () => ({
  appEventQueue: { flush: jest.fn(async () => undefined) },
}));

let mockParams: Record<string, string> = {};
jest.mock('expo-router', () => ({
  router: { push: jest.fn(), back: jest.fn(), replace: jest.fn() },
  useLocalSearchParams: () => mockParams,
}));

const me = (over: Record<string, unknown> = {}) => ({
  id: '3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718',
  username: 'sam_eats',
  created_at: '2026-11-02T09:14:00Z',
  is_spawner: false,
  spawns_left: 0,
  email_confirmed: false,
  confirmation_prompt: false,
  has_password: true,
  ...over,
});

let mockMe = me();
const DIDNT = 'That code didn’t work. Check it, or ask for a new one.';
const code = () => screen.getByLabelText('Code');

async function open(
  handler: (
    req: Parameters<Parameters<typeof mockFetch>[0]>[0],
  ) => ReturnType<Parameters<typeof mockFetch>[0]>,
) {
  resetAuth(userSession);
  const calls = mockFetch((req) => (route(req) === 'GET /me' ? { body: mockMe } : handler(req)));
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <ConfirmEmailScreen />
    </Wrapper>,
  );
  return calls.requests;
}

beforeEach(() => {
  jest.clearAllMocks();
  mockParams = {};
  mockMe = me();
});

describe('Check your email', () => {
  it('names the account’s address when none was passed', async () => {
    mockMe = me({ email: 'sam@example.com' });
    await open(() => ({ body: {} }));
    expect(await screen.findByText(/We sent a code to sam@example\.com\./)).toBeTruthy();
  });

  it('does not name the old address for a code sent to a new one', async () => {
    mockMe = me({ email: 'sam@example.com', email_confirmed: true });
    mockParams = { change: '1' };
    await open(() => ({ body: {} }));
    expect(screen.getByText(/We sent a code to your email\./)).toBeTruthy();
    expect(screen.queryByText(/sam@example/)).toBeNull();
  });

  it('says where the code went: the address that was typed, or “your email” after a reinstall', async () => {
    mockParams = { email: 'sam@example.com' };
    await open(() => ({ status: 204 }));
    expect(screen.getByText(/We sent a code to sam@example\.com\./)).toBeTruthy();
  });

  it('says “your email” when it does not know the address', async () => {
    await open(() => ({ status: 204 }));
    expect(screen.getByText(/We sent a code to your email\./)).toBeTruthy();
  });

  it('has one field iOS can suggest the code in, and takes digits only', async () => {
    await open(() => ({ status: 204 }));
    expect(code().props.textContentType).toBe('oneTimeCode');
    expect(code().props.autoComplete).toBe('one-time-code');
    await fireEvent.changeText(code(), '12 34-5');
    expect(code().props.value).toBe('12345');
    expect(screen.getByRole('button', { name: 'Confirm' }).props.accessibilityState.disabled).toBe(
      true,
    );
  });

  it('sends the code as the sixth digit lands, and closes once the email is confirmed', async () => {
    const requests = await open((req) =>
      route(req) === 'POST /me/email/confirm'
        ? { body: me({ email_confirmed: true }) }
        : { status: 204 },
    );
    await fireEvent.changeText(code(), '123456');
    await waitFor(() => expect(router.back).toHaveBeenCalled());
    expect(requests.find((r) => route(r) === 'POST /me/email/confirm')?.body).toEqual({
      code: '123456',
    });
  });

  it('says a wrong, expired or used code the same way, and lets it be typed again', async () => {
    const requests = await open((req) =>
      route(req) === 'POST /me/email/confirm' ? problem(422, 'invalid_code') : { status: 204 },
    );
    await fireEvent.changeText(code(), '123456');
    await waitFor(() => expect(screen.getByText(DIDNT)).toBeTruthy());
    expect(router.back).not.toHaveBeenCalled();
    await fireEvent.changeText(code(), '12345');
    expect(screen.queryByText(DIDNT)).toBeNull();
    await fireEvent.changeText(code(), '654321');
    await waitFor(() =>
      expect(requests.filter((r) => route(r) === 'POST /me/email/confirm')).toHaveLength(2),
    );
  });

  it('asks for a new code when too many were tried', async () => {
    await open((req) =>
      route(req) === 'POST /me/email/confirm' ? problem(429, 'too_many_attempts') : { status: 204 },
    );
    await fireEvent.changeText(code(), '123456');
    await waitFor(() =>
      expect(screen.getByText('Too many tries. Ask for a new code.')).toBeTruthy(),
    );
  });

  it('closes with Later, and is never a wall', async () => {
    await open(() => ({ status: 204 }));
    await fireEvent.press(screen.getByRole('button', { name: 'Later' }));
    expect(router.back).toHaveBeenCalled();
  });
});

describe('a new code', () => {
  it('is sent, empties the boxes, and waits a minute before the next', async () => {
    jest.useFakeTimers({ now: new Date('2026-12-18T10:00:00Z'), doNotFake: ['setImmediate'] });
    const requests = await open(() => ({ status: 204 }));
    await fireEvent.changeText(code(), '12345');
    await fireEvent.press(screen.getByRole('button', { name: 'Send a new code' }));
    await waitFor(() => expect(screen.getByText('A new code is on its way.')).toBeTruthy());
    expect(requests.some((r) => route(r) === 'POST /me/email/code')).toBe(true);
    expect(code().props.value).toBe('');
    expect(
      screen.getByRole('button', { name: 'New code in 60s' }).props.accessibilityState.disabled,
    ).toBe(true);

    await act(async () => {
      jest.advanceTimersByTime(61_000);
    });
    expect(
      screen.getByRole('button', { name: 'Send a new code' }).props.accessibilityState.disabled,
    ).toBe(false);
    jest.useRealTimers();
  });

  it('counts down the seconds the server asks for', async () => {
    jest.useFakeTimers({ now: new Date('2026-12-18T10:00:00Z'), doNotFake: ['setImmediate'] });
    await open((req) =>
      route(req) === 'POST /me/email/code'
        ? { ...problem(429, 'rate_limited'), headers: { 'Retry-After': '37' } }
        : { status: 204 },
    );
    await fireEvent.press(screen.getByRole('button', { name: 'Send a new code' }));
    await waitFor(() => expect(screen.getByText('Try again in 37 seconds')).toBeTruthy());
    expect(screen.getByRole('button', { name: 'New code in 37s' })).toBeTruthy();
    jest.useRealTimers();
  });

  it('treats “already confirmed” as done', async () => {
    const requests = await open((req) => {
      if (route(req) === 'POST /me/email/code') {
        mockMe = me({ email_confirmed: true });
        return problem(409, 'email_already_confirmed');
      }
      return { status: 204 };
    });
    await fireEvent.press(screen.getByRole('button', { name: 'Send a new code' }));
    await waitFor(() => expect(router.back).toHaveBeenCalled());
    expect(requests.filter((r) => route(r) === 'GET /me').length).toBeGreaterThan(1);
  });
});

describe('the reminder on My account', () => {
  async function openMe(over: Record<string, unknown>) {
    resetAuth(userSession);
    mockFetch(() => ({ body: me(over) }));
    const Wrapper = wrapperFor(createTestQueryClient());
    await render(
      <Wrapper>
        <MeScreen />
      </Wrapper>,
    );
  }

  it('shows for an account that has to confirm, opens the code screen, and goes away for the session', async () => {
    await openMe({ confirmation_prompt: true });
    const banner = await screen.findByRole('button', { name: 'Confirm your email' });
    await fireEvent.press(banner);
    expect(router.push).toHaveBeenCalledWith('/confirm-email');

    await fireEvent.press(screen.getByRole('button', { name: 'Dismiss' }));
    expect(screen.queryByRole('button', { name: 'Confirm your email' })).toBeNull();
    expect(useAuthStore.getState().dismissedReminders).toEqual([
      '3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718',
    ]);
  });

  it('is not there for an account that has nothing to confirm, or one that is new (it gets the sheet instead)', async () => {
    await openMe({ confirmation_prompt: false });
    await screen.findByText('Email');
    expect(screen.queryByRole('button', { name: 'Confirm your email' })).toBeNull();
  });

  it('has an Email row: Confirmed, or Confirm now', async () => {
    await openMe({ email_confirmed: true });
    expect(await screen.findByText('Confirmed')).toBeTruthy();
    expect(screen.queryByText('Confirm now')).toBeNull();
  });

  it('opens the code screen from the Email row', async () => {
    await openMe({ email_confirmed: false });
    await fireEvent.press(await screen.findByText('Confirm now'));
    expect(router.push).toHaveBeenCalledWith('/confirm-email');
  });
});

describe('the Accounts sheet', () => {
  it('says “Confirm your email” on the row of the account that has to', async () => {
    resetAuth(userSession);
    useAuthStore.getState().setAccounts([
      { id: '3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718', username: 'sam_eats' },
      { id: '9b1d5c3e-2f4a-4c6b-8d7e-1a2b3c4d5e6f', username: 'kai_cooks' },
    ] as never);
    mockFetch(() => ({ body: me({ confirmation_prompt: true }) }));
    const Wrapper = wrapperFor(createTestQueryClient());
    await render(
      <Wrapper>
        <AccountsSheet />
      </Wrapper>,
    );
    expect(await screen.findByText('Confirm your email')).toBeTruthy();
    // Only the account in use: the others are not asked about until they are switched to.
    expect(screen.getAllByText('Confirm your email')).toHaveLength(1);
  });
});
