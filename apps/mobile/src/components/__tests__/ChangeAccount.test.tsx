import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { Alert } from 'react-native';
import { router } from 'expo-router';

import MeScreen from '@/app/(tabs)/me';
import ConfirmEmailScreen from '@/app/confirm-email';
import ManageAccountScreen from '@/app/manage-account';
import { ChangeEmailForm } from '@/components/account/ChangeEmailForm';
import { ChangePasswordForm } from '@/components/account/ChangePasswordForm';
import { logIn } from '@/auth/session';
import { loadKnownEmail, saveKnownEmail } from '@/lib/knownEmail';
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
    await open(<ChangePasswordForm />, () => ({ status: 204 }));
    expect(press().props.accessibilityState.disabled).toBe(true);
    await fill('old password 1', 'short');
    expect(press().props.accessibilityState.disabled).toBe(true);
    await fill('old password 1', 'old password 1');
    expect(press().props.accessibilityState.disabled).toBe(true);
    await fill('old password 1', 'a brand new one');
    expect(press().props.accessibilityState.disabled).toBe(false);
  });

  it('keeps the new session the answer brings, because the old tokens are dead', async () => {
    const requests = await open(<ChangePasswordForm />, () => ({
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
    await open(<ChangePasswordForm />, () => problem(403, 'wrong_password'));
    await fill('wrong one 12', 'a brand new one');
    await fireEvent.press(press());
    await waitFor(() => expect(screen.getByText('That password isn’t right.')).toBeTruthy());
    expect(router.back).not.toHaveBeenCalled();
    // Typing again clears it.
    await fireEvent.changeText(screen.getByLabelText('Current password'), 'another try 1');
    expect(screen.queryByText('That password isn’t right.')).toBeNull();
  });

  it('says to wait when it is asked to', async () => {
    await open(<ChangePasswordForm />, () => ({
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
    const requests = await open(<ChangeEmailForm />, () => ({ status: 204 }));
    expect(screen.getByText(/Your old address gets a warning from us/)).toBeTruthy();
    await fill(' new@example.com ', 'my password 1');
    await fireEvent.press(screen.getByRole('button', { name: 'Send code' }));
    await waitFor(() =>
      expect(router.replace).toHaveBeenCalledWith({
        pathname: '/confirm-email',
        params: { email: 'new@example.com', fresh: '1', change: '1' },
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
    await open(<ChangeEmailForm />, () => problem(403, 'wrong_password'));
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

  it('has one row for the email and the password', async () => {
    await openMe();
    await fireEvent.press(await screen.findByText('Manage email and password'));
    expect(router.push).toHaveBeenLastCalledWith('/manage-account');
    expect(screen.queryByText('Change email')).toBeNull();
    expect(screen.queryByText('Change password')).toBeNull();
  });

  it('leaves the password out of the row for an account that has none (Apple)', async () => {
    await openMe({ has_password: false });
    expect(await screen.findByText('Manage email')).toBeTruthy();
    expect(screen.queryByText('Manage email and password')).toBeNull();
  });

  it('says what a pending change of address waits for, with Resend', async () => {
    await savePendingEmail(SAM, 'new@example.com');
    await openMe();
    expect(await screen.findByText('Waiting for the code we sent to new@example.com')).toBeTruthy();
    await fireEvent.press(screen.getByText('Resend'));
    expect(router.push).toHaveBeenLastCalledWith({
      pathname: '/confirm-email',
      params: { email: 'new@example.com', change: '1' },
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

describe('My account’s email row', () => {
  it('shows the address and whether it is confirmed', async () => {
    await open(<MeScreen />, (req) =>
      route(req) === 'GET /me' ? { body: me({ email: 'sam@example.com' }) } : { body: {} },
    );
    expect(await screen.findByText('sam@example.com\nConfirmed')).toBeTruthy();
  });
});

describe('My account’s AI consent row', () => {
  const AGREED = { version: 1, agreed_at: '2026-12-19T09:14:00Z' };

  it('says when it was given, and withdraws it after a confirmation', async () => {
    const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
    let consent: typeof AGREED | null = AGREED;
    const requests = await open(<MeScreen />, (req) => {
      if (route(req) === 'DELETE /me/ai-consent') {
        consent = null;
        return { status: 204 };
      }
      return route(req) === 'GET /me' ? { body: me({ ai_consent: consent }) } : { body: {} };
    });
    expect(await screen.findByText('Agreed on 19 Dec 2026')).toBeTruthy();
    await fireEvent.press(screen.getByText('Withdraw'));
    expect(requests.map(route)).not.toContain('DELETE /me/ai-consent');
    await act(async () => alert.mock.calls[0]?.[2]?.[1]?.onPress?.());
    expect(await screen.findByText(/^Not given\./)).toBeTruthy();
    expect(requests.map(route)).toContain('DELETE /me/ai-consent');
    expect(screen.queryByText('Withdraw')).toBeNull();
    alert.mockRestore();
  });

  it('is not there on a server that keeps no consents', async () => {
    await open(<MeScreen />, () => ({ body: me() }));
    expect(await screen.findByText('Manage email and password')).toBeTruthy();
    expect(screen.queryByText('AI consent')).toBeNull();
  });
});

describe('Manage email and password', () => {
  const openPage = (over: Record<string, unknown> = {}) =>
    open(<ManageAccountScreen />, () => ({ body: me(over) }));

  it('shows the address this phone knows, both forms', async () => {
    await saveKnownEmail(SAM, 'sam@example.com');
    await openPage();
    expect(await screen.findByText('sam@example.com')).toBeTruthy();
    expect(screen.getByLabelText('New email')).toBeTruthy();
    expect(screen.getByLabelText('Current password')).toBeTruthy();
    expect(screen.queryByText(/Waiting for the code/)).toBeNull();
  });

  it('shows the address the server sends, over the one this phone kept', async () => {
    await saveKnownEmail(SAM, 'old@example.com');
    await openPage({ email: 'sam@example.com' });
    expect(await screen.findByText('sam@example.com')).toBeTruthy();
    expect(screen.queryByText('old@example.com')).toBeNull();
  });

  it('shows no address for an account that has none', async () => {
    await saveKnownEmail(SAM, 'old@example.com');
    await openPage({ email: null });
    expect(await screen.findByText('Confirmed')).toBeTruthy();
    expect(screen.queryByText('old@example.com')).toBeNull();
  });

  it('keeps the wait for a code, and the way back to typing it', async () => {
    await savePendingEmail(SAM, 'new@example.com');
    await openPage();
    await fireEvent.press(await screen.findByRole('button', { name: 'Enter the code' }));
    expect(screen.getByText('Waiting for the code we sent to new@example.com')).toBeTruthy();
    expect(router.push).toHaveBeenLastCalledWith({
      pathname: '/confirm-email',
      params: { email: 'new@example.com', change: '1' },
    });
  });

  it('has no password part, and no forms, for an account without one', async () => {
    await openPage({ has_password: false });
    expect(await screen.findByRole('header', { name: 'Email' })).toBeTruthy();
    expect(screen.queryByRole('header', { name: 'Password' })).toBeNull();
    expect(screen.queryByLabelText('New email')).toBeNull();
    expect(screen.queryByLabelText('Current password')).toBeNull();
  });

  it('remembers the address typed to log in', async () => {
    await open(<></>, () => ({
      body: {
        kind: 'user',
        tokens: {
          token_type: 'Bearer',
          access_token: 'a',
          access_token_expires_in: 3600,
          refresh_token: 'r',
          refresh_token_expires_in: 7776000,
        },
        user: { id: SAM, username: 'sam_eats', created_at: '2026-11-02T09:14:00Z' },
      },
    }));
    await act(
      async () =>
        void (await logIn({ method: 'email', email: 'sam@example.com', password: 'a password 1' })),
    );
    await expect(loadKnownEmail(SAM)).resolves.toBe('sam@example.com');
  });
});

describe('confirming the new address', () => {
  it('stays open for a confirmed account, so the code can be typed', async () => {
    await savePendingEmail(SAM, 'new@example.com');
    mockParams = { email: 'new@example.com', change: '1' };
    const requests = await open(<ConfirmEmailScreen />, () => ({ body: me() }));
    await waitFor(() => expect(requests.some((r) => route(r) === 'GET /me')).toBe(true));
    await act(async () => void (await new Promise((done) => setTimeout(done, 50))));
    expect(router.back).not.toHaveBeenCalled();
    expect(screen.getByLabelText('Code')).toBeTruthy();
  });

  it('clears what was waited for, and remembers the new address', async () => {
    await savePendingEmail(SAM, 'new@example.com');
    mockParams = { email: 'new@example.com', change: '1' };
    await open(<ConfirmEmailScreen />, (req) =>
      route(req) === 'POST /me/email/confirm'
        ? { body: me({ email_confirmed: true }) }
        : { body: me() },
    );
    await fireEvent.changeText(screen.getByLabelText('Code'), '123456');
    await waitFor(() => expect(router.back).toHaveBeenCalled());
    await expect(loadPendingEmail(SAM)).resolves.toBeNull();
    await expect(loadKnownEmail(SAM)).resolves.toBe('new@example.com');
  });
});
