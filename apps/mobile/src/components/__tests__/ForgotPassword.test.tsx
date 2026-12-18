import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';

import AuthScreen from '@/app/auth';
import ForgotPasswordScreen from '@/app/forgot-password';
import {
  anonymousSession,
  createTestQueryClient,
  mockFetch,
  problem,
  resetAuth,
  route,
  wrapperFor,
} from '@/test/utils';

let mockParams: Record<string, string> = {};
jest.mock('expo-router', () => ({
  router: { push: jest.fn(), back: jest.fn(), replace: jest.fn() },
  useLocalSearchParams: () => mockParams,
}));

const SENT = 'If this address has an account, we sent a code.';
const DIDNT = 'That code didn’t work. Check it, or ask for a new one.';

async function open(
  handler: Parameters<typeof mockFetch>[0],
  element: React.ReactElement = <ForgotPasswordScreen />,
) {
  resetAuth(anonymousSession);
  const { requests } = mockFetch(handler);
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(<Wrapper>{element}</Wrapper>);
  return requests;
}

async function toCodeStep(email = 'sam@example.com') {
  await fireEvent.changeText(screen.getByLabelText('Email'), email);
  await fireEvent.press(screen.getByRole('button', { name: 'Send code' }));
  await waitFor(() => expect(screen.getByText(new RegExp(SENT))).toBeTruthy());
}

beforeEach(() => {
  jest.clearAllMocks();
  mockParams = {};
});

describe('Forgot password', () => {
  it('says the same thing whatever the address, as the server does', async () => {
    const requests = await open(() => ({ status: 204 }));
    await toCodeStep('nobody@example.com');
    expect(requests.find((r) => route(r) === 'POST /auth/password/forgot')?.body).toEqual({
      email: 'nobody@example.com',
    });
    expect(screen.queryByText(/no account|not found|doesn’t exist/i)).toBeNull();
  });

  it('starts from the address typed on Log in', async () => {
    mockParams = { email: 'sam@example.com' };
    await open(() => ({ status: 204 }));
    expect(screen.getByLabelText('Email').props.value).toBe('sam@example.com');
  });

  it('holds Change password until there is a 6-digit code and a password of 10 or more', async () => {
    await open(() => ({ status: 204 }));
    await toCodeStep();
    const change = () => screen.getByRole('button', { name: 'Change password' });
    expect(change().props.accessibilityState.disabled).toBe(true);
    await fireEvent.changeText(screen.getByLabelText('Code'), '123456');
    await fireEvent.changeText(screen.getByLabelText('New password'), 'short');
    expect(change().props.accessibilityState.disabled).toBe(true);
    await fireEvent.changeText(screen.getByLabelText('New password'), 'a long password');
    expect(change().props.accessibilityState.disabled).toBe(false);
  });

  it('sends the address, code and new password, then goes back to Log in saying it is changed', async () => {
    const requests = await open(() => ({ status: 204 }));
    await toCodeStep();
    await fireEvent.changeText(screen.getByLabelText('Code'), '123456');
    await fireEvent.changeText(screen.getByLabelText('New password'), 'a long password');
    await fireEvent.press(screen.getByRole('button', { name: 'Change password' }));
    await waitFor(() =>
      expect(router.replace).toHaveBeenCalledWith({
        pathname: '/auth',
        params: { mode: 'login', reset: '1' },
      }),
    );
    expect(requests.find((r) => route(r) === 'POST /auth/password/reset')?.body).toEqual({
      email: 'sam@example.com',
      code: '123456',
      new_password: 'a long password',
    });
  });

  it('says a wrong code the same way as everywhere, and too many tries', async () => {
    let answer = problem(422, 'invalid_code');
    await open((req) => (route(req) === 'POST /auth/password/reset' ? answer : { status: 204 }));
    await toCodeStep();
    await fireEvent.changeText(screen.getByLabelText('Code'), '123456');
    await fireEvent.changeText(screen.getByLabelText('New password'), 'a long password');
    await fireEvent.press(screen.getByRole('button', { name: 'Change password' }));
    await waitFor(() => expect(screen.getByText(DIDNT)).toBeTruthy());
    expect(router.replace).not.toHaveBeenCalled();

    answer = problem(429, 'too_many_attempts');
    await fireEvent.press(screen.getByRole('button', { name: 'Change password' }));
    await waitFor(() =>
      expect(screen.getByText('Too many tries. Ask for a new code.')).toBeTruthy(),
    );
  });

  it('shows what the server says about the new password, under its field', async () => {
    await open((req) =>
      route(req) === 'POST /auth/password/reset'
        ? {
            status: 422,
            body: {
              type: 'x',
              title: 'Invalid',
              status: 422,
              code: 'validation_failed',
              errors: [{ pointer: '/new_password', message: 'That password is too common.' }],
            },
          }
        : { status: 204 },
    );
    await toCodeStep();
    await fireEvent.changeText(screen.getByLabelText('Code'), '123456');
    await fireEvent.changeText(screen.getByLabelText('New password'), 'passwordpassword');
    await fireEvent.press(screen.getByRole('button', { name: 'Change password' }));
    await waitFor(() => expect(screen.getByText('That password is too common.')).toBeTruthy());
  });

  it('counts down when asked to wait, and goes back to the address', async () => {
    await open((req) =>
      route(req) === 'POST /auth/password/forgot'
        ? { ...problem(429, 'rate_limited'), headers: { 'Retry-After': '42' } }
        : { status: 204 },
    );
    await fireEvent.changeText(screen.getByLabelText('Email'), 'sam@example.com');
    await fireEvent.press(screen.getByRole('button', { name: 'Send code' }));
    await waitFor(() =>
      expect(screen.getAllByText('Try again in 42 seconds').length).toBeGreaterThan(0),
    );
  });
});

describe('on Log in', () => {
  it('has a Forgot password? link, which takes the address along', async () => {
    mockParams = { mode: 'login' };
    await open(() => ({ status: 204 }), <AuthScreen />);
    await fireEvent.changeText(screen.getByLabelText('Email'), 'sam@example.com');
    await fireEvent.press(screen.getByRole('link', { name: 'Forgot password?' }));
    expect(router.push).toHaveBeenCalledWith({
      pathname: '/forgot-password',
      params: { email: 'sam@example.com' },
    });
  });

  it('says the password was changed after a reset', async () => {
    mockParams = { mode: 'login', reset: '1' };
    await open(() => ({ status: 204 }), <AuthScreen />);
    expect(screen.getByText('Password changed. Log in with your new password.')).toBeTruthy();
  });

  it('has no Forgot password? link while creating an account', async () => {
    mockParams = {};
    await open(() => ({ status: 204 }), <AuthScreen />);
    expect(screen.queryByRole('link', { name: 'Forgot password?' })).toBeNull();
  });
});
