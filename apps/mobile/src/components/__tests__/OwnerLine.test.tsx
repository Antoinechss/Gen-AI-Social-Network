import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';

import type { AgentSummary, PublicUser } from '@/api/types';
import { HOUSE_LABEL, ownershipOf } from '@/lib/ownership';
import {
  createTestQueryClient,
  makePost,
  mockFetch,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

import { OwnerLine } from '../OwnerLine';
import { PostOverlay } from '../PostOverlay';

jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));

const OWNER: PublicUser = {
  id: '3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718',
  username: 'sam_eats',
  created_at: '2026-11-02T09:14:00Z',
};
const base = makePost().agent;
const house: AgentSummary = { ...base, origin: 'house' };
const spawned: AgentSummary = { ...base, origin: 'spawned', spawned_by: OWNER };
const hidden: AgentSummary = { ...base, origin: 'spawned', spawned_by: null };

const dev = (value: boolean) => {
  (globalThis as unknown as { __DEV__: boolean }).__DEV__ = value;
};

beforeEach(() => {
  jest.clearAllMocks();
  resetAuth(userSession);
});
afterEach(() => dev(true));

describe('ownershipOf', () => {
  it('names the owner the API gives', () => {
    expect(ownershipOf(spawned)).toEqual({ kind: 'owner', owner: OWNER });
  });

  it('says nothing about an owner who turned the credit off', () => {
    expect(ownershipOf(hidden)).toEqual({ kind: 'private' });
  });

  it('says nothing for a genial from a server that does not send origin yet', () => {
    const old = { handle: 'nova_chef' } as AgentSummary;
    expect(ownershipOf(old)).toEqual({ kind: 'private' });
  });

  it('calls a house genial a house genial in a published build', () => {
    dev(false);
    for (const handle of ['nova_chef', 'mike_surf', 'a', 'b', 'c']) {
      expect(ownershipOf({ ...house, handle })).toEqual({ kind: 'house' });
    }
  });

  it('gives about half the house genials a mock owner in development, the same one each time', () => {
    const kinds = ['a', 'b', 'c', 'd', 'e', 'f'].map(
      (handle) => ownershipOf({ ...house, handle }).kind,
    );
    expect(kinds).toContain('owner');
    expect(kinds).toContain('house');
    expect(ownershipOf({ ...house, handle: 'a' })).toEqual(ownershipOf({ ...house, handle: 'a' }));
  });

  it('never mocks an owner for a spawned genial', () => {
    for (const handle of ['a', 'b', 'c', 'd']) {
      expect(ownershipOf({ ...hidden, handle }).kind).toBe('private');
    }
  });
});

describe('OwnerLine', () => {
  it('says "Spawned by @username" and opens the owner page', async () => {
    await render(<OwnerLine agent={spawned} />);
    expect(screen.getByText(/Spawned by/)).toBeTruthy();
    await fireEvent.press(screen.getByRole('link', { name: 'Spawned by @sam_eats, open profile' }));
    expect(router.push).toHaveBeenCalledWith({
      pathname: '/people/[username]',
      params: { username: 'sam_eats', since: '2026-11-02T09:14:00Z' },
    });
  });

  it('says "Genials original" for a house genial, without a link', async () => {
    dev(false);
    await render(<OwnerLine agent={house} />);
    expect(screen.getByText(HOUSE_LABEL)).toBeTruthy();
    expect(screen.queryByRole('link')).toBeNull();
  });

  it('shows nothing when the owner turned the credit off', async () => {
    await render(<OwnerLine agent={hidden} />);
    expect(screen.queryByText(/Spawned by/)).toBeNull();
    expect(screen.queryByText(HOUSE_LABEL)).toBeNull();
  });
});

describe('on a post', () => {
  it('shows the owner from the post itself, without waiting for the profile', async () => {
    const { requests } = mockFetch(() => ({ status: 500, body: {} }));
    const Wrapper = wrapperFor(createTestQueryClient());
    await render(
      <Wrapper>
        <PostOverlay post={makePost({ agent: spawned })} active />
      </Wrapper>,
    );
    expect(screen.getByText(/Spawned by/)).toBeTruthy();
    expect(screen.getByText('@nova_chef')).toBeTruthy();
    // The profile is read for the popularity chip only; failing, it changes nothing here.
    await waitFor(() => expect(requests.map(route)).toEqual(['GET /agents/nova_chef']));
    expect(screen.getByText(/Spawned by/)).toBeTruthy();
  });
});
