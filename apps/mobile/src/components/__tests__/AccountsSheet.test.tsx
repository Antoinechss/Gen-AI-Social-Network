import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { Alert } from 'react-native';
import { router } from 'expo-router';

import MeScreen from '@/app/(tabs)/me';
import AccountsSheet from '@/app/accounts';
import AuthScreen from '@/app/auth';
import { useAuthStore } from '@/auth/store';
import {
  saveAccount,
  saveSession,
  loadAccounts,
  MAX_ACCOUNTS,
  type StoredSession,
} from '@/auth/tokenStorage';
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
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));
jest.mock('@/views/appViewQueue', () => ({ viewQueue: { flush: jest.fn(async () => undefined) } }));
jest.mock('@/views/appEvents', () => ({
  appEventQueue: { flush: jest.fn(async () => undefined) },
}));

type UserSession = Extract<StoredSession, { kind: 'user' }>;
const sam = userSession as UserSession;
const kai: UserSession = {
  kind: 'user',
  accessToken: 'kai-access',
  refreshToken: 'kai-refresh',
  user: {
    id: '9b1d5c3e-2f4a-4c6b-8d7e-1a2b3c4d5e6f',
    username: 'kai_cooks',
    created_at: '2026-11-05T09:00:00Z',
  },
};

const tokens = (prefix: string) => ({
  token_type: 'Bearer',
  access_token: `${prefix}-access`,
  access_token_expires_in: 3600,
  refresh_token: `${prefix}-refresh`,
  refresh_token_expires_in: 7776000,
});

async function signedInWithKai() {
  await saveAccount(kai);
  await saveSession(sam);
  resetAuth(sam);
  useAuthStore.getState().setAccounts(await loadAccounts());
}

async function show(element: React.ReactElement) {
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(<Wrapper>{element}</Wrapper>);
}

beforeEach(() => {
  jest.clearAllMocks();
  mockParams = {};
  resetAuth(sam);
});

describe('the accounts sheet', () => {
  it('lists the accounts, a check on the one in use, and Add account', async () => {
    await signedInWithKai();
    await show(<AccountsSheet />);

    expect(screen.getByText('@sam_eats')).toBeTruthy();
    expect(screen.getByText('@kai_cooks')).toBeTruthy();
    expect(screen.getAllByLabelText('Current account')).toHaveLength(1);
    expect(screen.getByText('Add account')).toBeTruthy();
  });

  it('switches at once when an account is chosen, with its own token, and closes', async () => {
    await signedInWithKai();
    const { requests } = mockFetch(() => ({
      body: { kind: 'user', tokens: tokens('kai2'), user: kai.user },
    }));
    await show(<AccountsSheet />);

    await fireEvent.press(screen.getByText('@kai_cooks'));

    await waitFor(() => expect(router.back).toHaveBeenCalledTimes(1));
    expect(requests.filter((r) => route(r) === 'POST /auth/refresh')[0]?.body).toEqual({
      refresh_token: 'kai-refresh',
    });
    expect(useAuthStore.getState().session).toMatchObject({ user: { username: 'kai_cooks' } });
  });

  it('closes without changing anything when the account in use is chosen', async () => {
    await signedInWithKai();
    const { requests } = mockFetch(() => ({ status: 500 }));
    await show(<AccountsSheet />);

    await fireEvent.press(screen.getByText('@sam_eats'));

    expect(router.back).toHaveBeenCalledTimes(1);
    // The sheet reads who it is for (the reminder), and sends nothing else.
    expect(requests.filter((r) => route(r) !== 'GET /me')).toHaveLength(0);
  });

  it('sends an account whose session has ended to sign in again', async () => {
    await signedInWithKai();
    mockFetch(() => problem(401, 'invalid_token'));
    await show(<AccountsSheet />);

    await fireEvent.press(screen.getByText('@kai_cooks'));

    await waitFor(() =>
      expect(router.replace).toHaveBeenCalledWith({
        pathname: '/auth',
        params: { mode: 'login', expired: 'kai_cooks' },
      }),
    );
    expect(useAuthStore.getState().session).toMatchObject({ user: { username: 'sam_eats' } });
  });

  it('says “Signed out. Sign in again.” on an account that ended, and goes straight to Log in for it', async () => {
    await signedInWithKai();
    const accounts = useAuthStore.getState().accounts;
    useAuthStore
      .getState()
      .setAccounts(accounts.map((a) => (a.username === 'kai_cooks' ? { ...a, expired: true } : a)));
    const { requests } = mockFetch(() => ({ status: 500 }));
    await show(<AccountsSheet />);

    expect(screen.getByText('Signed out. Sign in again.')).toBeTruthy();
    await fireEvent.press(screen.getByText('@kai_cooks'));

    expect(router.replace).toHaveBeenCalledWith({
      pathname: '/auth',
      params: { mode: 'login', expired: 'kai_cooks' },
    });
    // No call is made for an account we know is out.
    expect(requests.filter((r) => route(r) === 'POST /auth/refresh')).toHaveLength(0);
  });

  it('says so, and stays, when the server can’t be reached', async () => {
    await signedInWithKai();
    jest.spyOn(console, 'warn').mockImplementation(() => undefined);
    mockFetch(() => {
      throw new TypeError('Network request failed');
    });
    await show(<AccountsSheet />);

    await fireEvent.press(screen.getByText('@kai_cooks'));

    await waitFor(() => expect(screen.getByText(/Couldn’t switch/)).toBeTruthy());
    expect(router.back).not.toHaveBeenCalled();
  });

  it('opens the normal sign-in for Add account, without signing anyone out', async () => {
    await signedInWithKai();
    await show(<AccountsSheet />);

    await fireEvent.press(screen.getByText('Add account'));

    expect(router.replace).toHaveBeenCalledWith({ pathname: '/auth', params: { mode: 'login' } });
    expect(useAuthStore.getState().session).toMatchObject({ user: { username: 'sam_eats' } });
  });

  it('allows ten accounts at most: Add account is off at ten', async () => {
    await signedInWithKai();
    const ids = Array.from(
      { length: MAX_ACCOUNTS - 2 },
      (_, index) => `${String(index).padStart(8, '0')}-0000-4000-8000-000000000000`,
    );
    for (const [index, id] of ids.entries()) {
      await saveAccount({
        ...kai,
        accessToken: `t${index}`,
        refreshToken: `r${index}`,
        user: { ...kai.user, id, username: `user_${index}` },
      });
    }
    useAuthStore.getState().setAccounts(await loadAccounts());
    expect(useAuthStore.getState().accounts).toHaveLength(MAX_ACCOUNTS);
    await show(<AccountsSheet />);

    await fireEvent.press(screen.getByText('Add account'));

    expect(screen.getByText(/10 accounts is the most/)).toBeTruthy();
    expect(router.replace).not.toHaveBeenCalled();
  });
});

describe('My account', () => {
  it('opens the sheet from the username', async () => {
    await show(<MeScreen />);
    await fireEvent.press(screen.getByLabelText('@sam_eats, switch account'));
    expect(router.push).toHaveBeenCalledWith('/accounts');
  });

  it('offers “Sign out of all accounts” only when there are two or more', async () => {
    await show(<MeScreen />);
    expect(screen.queryByText('Sign out of all accounts')).toBeNull();

    await act(async () =>
      useAuthStore.getState().setAccounts([
        { id: sam.user.id, username: 'sam_eats' },
        { id: kai.user.id, username: 'kai_cooks' },
      ]),
    );
    expect(screen.getByText('Sign out of all accounts')).toBeTruthy();
  });

  it('asks before signing out of all accounts', async () => {
    const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
    await show(<MeScreen />);
    await act(async () =>
      useAuthStore.getState().setAccounts([
        { id: sam.user.id, username: 'sam_eats' },
        { id: kai.user.id, username: 'kai_cooks' },
      ]),
    );

    await fireEvent.press(screen.getByText('Sign out of all accounts'));

    expect(alert).toHaveBeenCalledWith(
      'Sign out of all accounts?',
      expect.stringContaining('2 accounts'),
      expect.arrayContaining([expect.objectContaining({ style: 'destructive' })]),
    );
  });
});

describe('signing in again as an account whose session ended', () => {
  it('says whose session it was', async () => {
    mockParams = { mode: 'login', expired: 'kai_cooks' };
    await show(<AuthScreen />);
    expect(screen.getByText(/Your session for @kai_cooks has ended/)).toBeTruthy();
  });
});
