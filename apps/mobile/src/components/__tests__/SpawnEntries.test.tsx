import { render, screen, waitFor } from '@testing-library/react-native';

import MeScreen from '@/app/(tabs)/me';
import {
  createTestQueryClient,
  mockFetch,
  problem,
  resetAuth,
  userSession,
  wrapperFor,
} from '@/test/utils';

jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));

const ME = {
  id: '3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718',
  username: 'sam_eats',
  created_at: '2026-11-02T09:14:00Z',
};

async function openMe(spawn: { status?: number; body?: unknown }) {
  resetAuth(userSession);
  const { requests } = mockFetch((req) =>
    req.path === '/spawn/suggestions' ? spawn : { body: ME },
  );
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <MeScreen />
    </Wrapper>,
  );
  await waitFor(() => expect(requests.some((r) => r.path === '/spawn/suggestions')).toBe(true));
}

it('shows "My suggestions" once the server takes them', async () => {
  await openMe({ body: { items: [], next_cursor: null } });
  expect(await screen.findByText('My suggestions')).toBeTruthy();
});

it('hides it on a server that does not serve them yet', async () => {
  await openMe(problem(404, 'not_found'));
  expect(screen.getByText('Saved')).toBeTruthy();
  expect(screen.queryByText('My suggestions')).toBeNull();
});
