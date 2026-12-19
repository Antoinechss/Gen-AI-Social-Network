import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { Linking } from 'react-native';

import MeScreen from '@/app/(tabs)/me';
import AuthScreen from '@/app/auth';
import {
  anonymousSession,
  createTestQueryClient,
  mockFetch,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

jest.mock('expo-router', () => ({
  router: { push: jest.fn(), back: jest.fn(), replace: jest.fn() },
  useLocalSearchParams: () => ({}),
}));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));
jest.mock('@/views/appViewQueue', () => ({ viewQueue: { flush: jest.fn(async () => undefined) } }));
jest.mock('@/views/appEvents', () => ({
  appEventQueue: { flush: jest.fn(async () => undefined) },
}));

const RULE = 'Letters, numbers, . and _. 3 to 30 characters.';
const field = () => screen.getByLabelText('Username');
const type = (text: string) => fireEvent.changeText(field(), text);

const taken = {
  status: 409,
  body: { type: 'x', title: 'taken', status: 409, code: 'username_taken' },
};

async function openSignUp(handler = () => taken as never) {
  resetAuth(anonymousSession);
  const { requests } = mockFetch(handler);
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <AuthScreen />
    </Wrapper>,
  );
  await fireEvent.changeText(screen.getByLabelText('Email'), 'sam@example.com');
  await fireEvent.changeText(screen.getByLabelText('Password'), 'a long password');
  await fireEvent.press(screen.getByRole('checkbox', { name: 'I am 18 or older' }));
  return requests;
}

describe('the username on the sign-up form', () => {
  it('says the rule, lower-cases what is typed, and refuses a space or an accent as it is typed', async () => {
    await openSignUp();
    expect(screen.getByText(RULE)).toBeTruthy();
    await type('Sam Éats!');
    expect(field().props.value).toBe('samats');
    await type('Jade.VNC');
    expect(field().props.value).toBe('jade.vnc');
  });

  it('names the part that breaks the rule, and holds Create account until it is a good name', async () => {
    await openSignUp();
    const create = () => screen.getByRole('button', { name: 'Create account' });
    await type('_sam');
    expect(screen.getByText('Can’t start or end with . or _')).toBeTruthy();
    expect(create().props.accessibilityState.disabled).toBe(true);
    await type('sam..eats');
    expect(screen.getByText('No two of . or _ in a row')).toBeTruthy();
    await type('sam.eats');
    expect(screen.queryByText('No two of . or _ in a row')).toBeNull();
    expect(screen.getByText(RULE)).toBeTruthy();
    expect(create().props.accessibilityState.disabled).toBe(false);
  });

  it('does not call a name wrong while it is not finished', async () => {
    await openSignUp();
    await type('sam.');
    expect(screen.getByText(RULE)).toBeTruthy();
    await fireEvent(field(), 'blur');
    expect(screen.getByText('Can’t start or end with . or _')).toBeTruthy();
  });

  it('sends the name as it is, and says taken without saying which look-alike took it', async () => {
    const requests = await openSignUp();
    await type('jade.vnc');
    await fireEvent.press(screen.getByRole('button', { name: 'Create account' }));
    await waitFor(() => expect(screen.getByText('That name is taken. Try another.')).toBeTruthy());
    expect(requests.map(route)).toContain('POST /auth/signup');
    expect(requests.find((r) => route(r) === 'POST /auth/signup')?.body).toMatchObject({
      username: 'jade.vnc',
    });
    // It stays on the form, with the name to change.
    expect(field().props.value).toBe('jade.vnc');
    await type('jade.vnc2');
    expect(screen.queryByText('That name is taken. Try another.')).toBeNull();
  });
});

describe('who can sign up', () => {
  it('holds Create account until the person says they are 18 or older', async () => {
    const requests = await openSignUp();
    await type('sam.eats');
    const box = () => screen.getByRole('checkbox', { name: 'I am 18 or older' });
    const create = () => screen.getByRole('button', { name: 'Create account' });
    // `openSignUp` ticked it: untick.
    await fireEvent.press(box());
    expect(box().props.accessibilityState.checked).toBe(false);
    expect(create().props.accessibilityState.disabled).toBe(true);
    await fireEvent.press(create());
    expect(requests.map(route)).not.toContain('POST /auth/signup');
    await fireEvent.press(box());
    expect(create().props.accessibilityState.disabled).toBe(false);
  });

  it('links the terms and the privacy policy, and asks neither to log in', async () => {
    const open = jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
    await openSignUp();
    await fireEvent.press(screen.getByRole('link', { name: 'Terms' }));
    expect(open).toHaveBeenLastCalledWith('https://genialsocial.app/terms');
    await fireEvent.press(screen.getByRole('link', { name: 'Privacy Policy' }));
    expect(open).toHaveBeenLastCalledWith('https://genialsocial.app/privacy');
    await fireEvent.press(screen.getByText('Log in'));
    expect(screen.queryByRole('checkbox')).toBeNull();
    expect(screen.queryByRole('link', { name: 'Terms' })).toBeNull();
  });
});

describe('after sign-up', () => {
  it('goes to Check your email, with the address that was typed, and never blocks', async () => {
    await openSignUp(
      () =>
        ({
          status: 201,
          body: {
            kind: 'user',
            tokens: {
              token_type: 'Bearer',
              access_token: 'a',
              access_token_expires_in: 3600,
              refresh_token: 'r',
              refresh_token_expires_in: 7776000,
            },
            user: {
              id: '3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718',
              username: 'sam.eats',
              created_at: '2026-12-18T09:00:00Z',
            },
          },
        }) as never,
    );
    await type('sam.eats');
    await fireEvent.press(screen.getByRole('button', { name: 'Create account' }));
    await waitFor(() =>
      expect(jest.requireMock('expo-router').router.replace).toHaveBeenCalledWith({
        pathname: '/confirm-email',
        params: { email: 'sam@example.com', fresh: '1' },
      }),
    );
  });
});

describe('Change username', () => {
  async function openChange(
    stored = 'sam_eats',
    handler: (req: never) => never = () => taken as never,
  ) {
    resetAuth({
      ...userSession,
      user: { ...(userSession as { user: object }).user, username: stored },
    } as never);
    const { requests } = mockFetch((req) =>
      route(req) === 'GET /me'
        ? {
            body: {
              id: '3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718',
              username: stored,
              created_at: '2026-11-02T09:14:00Z',
              is_spawner: false,
              spawns_left: 0,
              email_confirmed: true,
              confirmation_prompt: false,
              has_password: true,
            },
          }
        : handler(req as never),
    );
    const Wrapper = wrapperFor(createTestQueryClient());
    await render(
      <Wrapper>
        <MeScreen />
      </Wrapper>,
    );
    await fireEvent.press(await screen.findByRole('button', { name: 'Edit' }));
    return requests;
  }

  it('shows a name made before the rule as it is, and holds Save while it is unchanged', async () => {
    await openChange('a__b');
    expect(field().props.value).toBe('a__b');
    // Never judged: it is the name in use.
    expect(screen.queryByText('No two of . or _ in a row')).toBeNull();
    expect(screen.getByRole('button', { name: 'Save' }).props.accessibilityState.disabled).toBe(
      true,
    );
  });

  it('checks the new name by the rule, and sends it', async () => {
    const requests = await openChange('sam_eats', () => ({ body: {} }) as never);
    await type('sam__eats');
    expect(screen.getByText('No two of . or _ in a row')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Save' }).props.accessibilityState.disabled).toBe(
      true,
    );
    await type('Sam.Eats');
    expect(field().props.value).toBe('sam.eats');
    await fireEvent.press(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(requests.some((r) => route(r) === 'PATCH /me')).toBe(true));
    expect(requests.find((r) => route(r) === 'PATCH /me')?.body).toEqual({ username: 'sam.eats' });
  });

  it('says taken on a 409', async () => {
    await openChange('sam_eats');
    await type('jade.vnc');
    await fireEvent.press(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(screen.getByText('That name is taken. Try another.')).toBeTruthy());
  });

  it('shows the answer’s own message on a 422 (the rule, or moderation)', async () => {
    await openChange(
      'sam_eats',
      () =>
        ({
          status: 422,
          body: {
            type: 'x',
            title: 'Refused',
            detail: 'That name is not allowed.',
            status: 422,
            code: 'validation_failed',
          },
        }) as never,
    );
    await type('jade.vnc');
    await fireEvent.press(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(screen.getByText(/That name is not allowed\./)).toBeTruthy());
  });
});
