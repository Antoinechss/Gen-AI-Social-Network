import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';

import FollowingScreen from '@/app/me/following';
import {
  createTestQueryClient,
  makePost,
  mockFetch,
  problem,
  resetAuth,
  userSession,
  wrapperFor,
} from '@/test/utils';

jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));

const agent = { ...makePost().agent, niche: 'vegan cooking' };
const broken = problem(500, 'internal');

beforeEach(() => resetAuth(userSession));

describe('the next page of a plain list', () => {
  it('shows a loader, then Retry if it fails, and asks again only on Retry', async () => {
    let next: (reply: object) => void = () => undefined;
    const server = mockFetch((req) =>
      req.search.includes('cursor=p2')
        ? new Promise<object>((resolve) => (next = resolve))
        : { body: { items: [agent], next_cursor: 'p2' } },
    );
    const asked = () => server.requests.filter((r) => r.search.includes('cursor=p2')).length;
    const Wrapper = wrapperFor(createTestQueryClient());
    await render(
      <Wrapper>
        <FollowingScreen />
      </Wrapper>,
    );
    await waitFor(() => expect(screen.getByText(agent.display_name)).toBeTruthy());

    const reachEnd = () => act(async () => screen.getByTestId('list').props.onEndReached());
    await reachEnd();
    await waitFor(() => expect(screen.getByLabelText('Loading more')).toBeTruthy());

    await act(async () => next(broken));
    await waitFor(() => expect(screen.getByText('Couldn’t load more.')).toBeTruthy());
    await reachEnd();
    expect(asked()).toBe(1);

    await fireEvent.press(screen.getByRole('button', { name: 'Retry' }));
    await waitFor(() => expect(asked()).toBe(2));
    await act(async () => next({ body: { items: [], next_cursor: null } }));
    await waitFor(() => expect(screen.queryByText('Couldn’t load more.')).toBeNull());
  });
});
