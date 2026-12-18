import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';

import MeScreen from '@/app/(tabs)/me';
import ChangeEmailScreen from '@/app/change-email';
import ChangePasswordScreen from '@/app/change-password';
import ConfirmEmailScreen from '@/app/confirm-email';
import { useAuthStore } from '@/auth/store';
import { loadSession } from '@/auth/tokenStorage';
import { clearPendingEmail, loadPendingEmail, savePendingEmail } from '@/lib/pendingEmail';
import {
  createTestQueryClient,
  mockFetch,
  problem,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

let mockParams: Record<string, string> = {};
jest.mock('expo-router', () => ({
  router: { push: jest.fn(), back: jest.fn(), replace: jest.fn() },
  useLocalSearchParams: () => mockParams,
}));

const SAM = '3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718';
const me = (over: Record<string, unknown> = {}) => ({
  id: SAM,
  username: 'sam_eats',
  created_at: '2026-11-02T09:14:00Z',
  is_spawner: false,
  spawns_left: 0,
  email_confirmed: true,
  confirmation_prompt: false,
  has_password: true,
  ...over,
});

async function open(element: React.ReactElement, handler: Parameters<typeof mockFetch>[0]) {
  resetAuth(userSession);
  const { requests } = mockFetch(handler);
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(<Wrapper>{element}</Wrapper>);
  return requests;
}

beforeEach(() => {
  jest.clearAllMocks();
  mockParams = {};
});

describe('Change password', () => {
  const press = () => screen.getByRole('button', { name: 'Change password' });
  async function fill(current: string, next: string) {
    await fireEvent.changeText(screen.getByLabelText('Current password'), current);
    await fireEvent.changeText(screen.getByLabelText('New password'), next);
  }

  it('holds the button until the new password is a good, different one', async () => {
    await open(<ChangePasswordScreen />, () => ({ status: 204 }));
    expect(press().props.accessibilityState.disabled).toBe(true);
    await fill('old password 1', 'short');
    expect(press().props.accessibilityState.disabled).toBe(true);
    await fill('old password 1', 'old password 1');
    expect(press().props.accessibilityState.disabled).toBe(true);
    await fill('old password 1', 'a brand new one');
    expect(press().props.accessibilityState.disabled).toBe(false);
  });

  it('keeps the new session the answer brings, because the old tokens are dead', async () => {
    const requests = await open(<ChangePasswordScreen />, () => ({
      body: {
        kind: 'user',
        tokens: {
          token_type: 'Bearer',
          access_token: 'fresh-access',
          access_token_expires_in: 3600,
          refresh_token: 'fresh-refresh',
          refresh_token_expires_in: 7776000,
        },
        user: { id: SAM, username: 'sam_eats', created_at: '2026-11-02T09:14:00Z' },
      },
    }));
    await fill('old password 1', 'a brand new one');
    await fireEvent.press(press());
    await waitFor(() => expect(router.back).toHaveBeenCalled());
    expect(requests.find((r) => route(r) === 'POST /me/password')?.body).toEqual({
      current_password: 'old password 1',
      new_password: 'a brand new one',
    });
    expect(useAuthStore.getState().session).toMatchObject({
      accessToken: 'fresh-access',
      refreshToken: 'fresh-refresh',
    });
    await expect(loadSession()).resolves.toMatchObject({ accessToken: 'fresh-access' });
  });

  it('says the current password is wrong, under its field', async () => {
    await open(<ChangePasswordScreen />, () => problem(403, 'wrong_password'));
    await fill('wrong one 12', 'a brand new one');
    await fireEvent.press(press());
    await waitFor(() => expect(screen.getByText('That password isn’t right.')).toBeTruthy());
    expect(router.back).not.toHaveBeenCalled();
    // Typing again clears it.
    await fireEvent.changeText(screen.getByLabelText('Current password'), 'another try 1');
    expect(screen.queryByText('That password isn’t right.')).toBeNull();
  });

  it('says to wait when it is asked to', async () => {
    await open(<ChangePasswordScreen />, () => ({
      ...problem(429, 'rate_limited'),
      headers: { 'Retry-After': '20' },
    }));
    await fill('old password 1', 'a brand new one');
    await fireEvent.press(press());
    await waitFor(() => expect(screen.getByText('Try again in 20 seconds')).toBeTruthy());
  });
});

describe('Change email', () => {
  async function fill(address: string, password: string) {
    await fireEvent.changeText(screen.getByLabelText('New email'), address);
    await fireEvent.changeText(screen.getByLabelText('Password'), password);
  }

  it('says the old address gets a warning, sends the code to the new one, and goes to the code screen', async () => {
    resetAuth(userSession);
    const requests = await open(<ChangeEmailScreen />, () => ({ status: 204 }));
    expect(screen.getByText(/Your old address gets a warning from us/)).toBeTruthy();
    await fill(' new@example.com ', 'my password 1');
    await fireEvent.press(screen.getByRole('button', { name: 'Send code' }));
    await waitFor(() =>
      expect(router.replace).toHaveBeenCalledWith({
        pathname: '/confirm-email',
        params: { email: 'new@example.com', fresh: '1' },
      }),
    );
    expect(requests.find((r) => route(r) === 'POST /me/email')?.body).toEqual({
      new_email: 'new@example.com',
      password: 'my password 1',
    });
    // Kept, to say what is waited for: the server never returns an address.
    await expect(loadPendingEmail(SAM)).resolves.toBe('new@example.com');
  });

  it('says the password is wrong, and does not keep the address', async () => {
    await open(<ChangeEmailScreen />, () => problem(403, 'wrong_password'));
    await fill('new@example.com', 'nope nope nope');
    await fireEvent.press(screen.getByRole('button', { name: 'Send code' }));
    await waitFor(() => expect(screen.getByText('That password isn’t right.')).toBeTruthy());
    expect(router.replace).not.toHaveBeenCalled();
    await expect(loadPendingEmail(SAM)).resolves.toBeNull();
  });
});

describe('My account, Account', () => {
  async function openMe(over: Record<string, unknown> = {}) {
    return open(<MeScreen />, () => ({ body: me(over) }));
  }

  it('has Change email and Change password for an account with a password', async () => {
    await openMe();
    await fireEvent.press(await screen.findByText('Change email'));
    expect(router.push).toHaveBeenLastCalledWith('/change-email');
    await fireEvent.press(screen.getByText('Change password'));
    expect(router.push).toHaveBeenLastCalledWith('/change-password');
  });

  it('hides both for an account that has no password (Apple)', async () => {
    await openMe({ has_password: false });
    await screen.findByText('Email');
    expect(screen.queryByText('Change email')).toBeNull();
    expect(screen.queryByText('Change password')).toBeNull();
  });

  it('says what a pending change of address waits for, with Resend', async () => {
    await savePendingEmail(SAM, 'new@example.com');
    await openMe();
    expect(await screen.findByText('Waiting for the code we sent to new@example.com')).toBeTruthy();
    await fireEvent.press(screen.getByText('Resend'));
    expect(router.push).toHaveBeenLastCalledWith({
      pathname: '/confirm-email',
      params: { email: 'new@example.com' },
    });
  });

  it('stops saying it once the code is typed', async () => {
    await savePendingEmail(SAM, 'new@example.com');
    await openMe();
    await screen.findByText('Waiting for the code we sent to new@example.com');
    await act(async () => void (await clearPendingEmail(SAM)));
    await waitFor(() => expect(screen.queryByText(/Waiting for the code/)).toBeNull());
    expect(screen.getByText('Confirmed')).toBeTruthy();
  });
});

describe('confirming the new address', () => {
  it('clears what was waited for', async () => {
    await savePendingEmail(SAM, 'new@example.com');
    mockParams = { email: 'new@example.com' };
    await open(<ConfirmEmailScreen />, (req) =>
      route(req) === 'POST /me/email/confirm'
        ? { body: me({ email_confirmed: true }) }
        : { body: me() },
    );
    await fireEvent.changeText(screen.getByLabelText('Code'), '123456');
    await waitFor(() => expect(router.back).toHaveBeenCalled());
    await expect(loadPendingEmail(SAM)).resolves.toBeNull();
  });
});
