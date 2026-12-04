import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';

import AuthScreen from '@/app/auth';
import {
  anonymousSession,
  createTestQueryClient,
  mockFetch,
  problem,
  resetAuth,
  route,
  userSession,
  wrapperFor,
  type RecordedRequest,
} from '@/test/utils';

jest.mock('expo-router', () => ({
  router: { push: jest.fn(), back: jest.fn() },
  useLocalSearchParams: () => ({ mode: 'signup' }),
}));

const REFUSED = 'This code doesn’t work. Ask the person who invited you.';
const session = {
  kind: 'user',
  tokens: {
    token_type: 'Bearer',
    access_token: 'a',
    access_token_expires_in: 900,
    refresh_token: 'r',
    refresh_token_expires_in: 900,
  },
  user: userSession.kind === 'user' ? userSession.user : undefined,
};

async function open(handler: Parameters<typeof mockFetch>[0]) {
  resetAuth(anonymousSession);
  const mocked = mockFetch(handler);
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <AuthScreen />
    </Wrapper>,
  );
  return mocked;
}

async function fillIn() {
  await fireEvent.changeText(screen.getByLabelText('Email'), 'sam@example.com');
  await fireEvent.changeText(screen.getByLabelText('Password'), 'correct-horse-battery');
  await fireEvent.changeText(screen.getByLabelText('Username'), 'sam_eats');
}

const signups = (requests: RecordedRequest[]) =>
  requests.filter((req) => route(req) === 'POST /auth/signup');

const press = () =>
  fireEvent.press(screen.getAllByRole('button', { name: 'Create account' }).at(-1)!);

beforeEach(() => jest.clearAllMocks());

it('asks for a code when the server needs one, and sends it', async () => {
  const { requests } = await open((req) =>
    req.path === '/auth/signup-options'
      ? { body: { invite_required: true } }
      : { status: 201, body: session },
  );
  await fireEvent.changeText(await screen.findByLabelText('Invite code'), ' 7kq2m-x9d4r ');
  await fillIn();
  await press();

  await waitFor(() => expect(router.back).toHaveBeenCalled());
  expect(signups(requests)[0]?.body).toMatchObject({ invite_code: '7kq2m-x9d4r' });
});

it('asks for nothing on an open server', async () => {
  const { requests } = await open((req) =>
    req.path === '/auth/signup-options'
      ? { body: { invite_required: false } }
      : { status: 201, body: session },
  );
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(screen.queryByLabelText('Invite code')).toBeNull();
  await fillIn();
  await press();

  await waitFor(() => expect(router.back).toHaveBeenCalled());
  expect(signups(requests)[0]?.body).not.toHaveProperty('invite_code');
});

it('shows the field and says why when a code is refused', async () => {
  await open((req) =>
    req.path === '/auth/signup-options'
      ? problem(404, 'not_found')
      : problem(422, 'invite_invalid'),
  );
  await fillIn();
  await press();

  await screen.findByText(REFUSED);
  expect(screen.getByLabelText('Invite code')).toBeTruthy();
});
