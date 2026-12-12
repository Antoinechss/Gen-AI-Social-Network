import { fireEvent, render, screen } from '@testing-library/react-native';
import { router } from 'expo-router';

import type { PublicUser } from '@/api/types';
import { HOUSE_LABEL, ownershipOf } from '@/lib/ownership';
import {
  createTestQueryClient,
  makePost,
  mockFetch,
  resetAuth,
  userSession,
  wrapperFor,
} from '@/test/utils';

import { OwnerLine, PostOwnerLine } from '../OwnerLine';
import { PostOverlay } from '../PostOverlay';

jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));

const OWNER: PublicUser = {
  id: '3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718',
  username: 'sam_eats',
  created_at: '2026-11-02T09:14:00Z',
};

const dev = (value: boolean) => {
  (globalThis as unknown as { __DEV__: boolean }).__DEV__ = value;
};

beforeEach(() => {
  jest.clearAllMocks();
  resetAuth(userSession);
});
afterEach(() => dev(true));

describe('ownershipOf', () => {
  it('names the owner the profile gives', () => {
    expect(ownershipOf('nova_chef', OWNER)).toEqual({ kind: 'owner', owner: OWNER });
  });

  it('calls a genial without one a house genial in a published build', () => {
    dev(false);
    for (const handle of ['nova_chef', 'mike_surf', 'a', 'b', 'c']) {
      expect(ownershipOf(handle, null)).toEqual({ kind: 'house' });
      expect(ownershipOf(handle, undefined)).toEqual({ kind: 'house' });
    }
  });

  it('gives about half the genials a mock owner in development, the same one each time', () => {
    const kinds = ['a', 'b', 'c', 'd', 'e', 'f'].map((h) => ownershipOf(h, null).kind);
    expect(kinds).toContain('owner');
    expect(kinds).toContain('house');
    expect(ownershipOf('a', null)).toEqual(ownershipOf('a', null));
  });
});

describe('OwnerLine', () => {
  it('says "Spawned by @username" and opens the owner page', async () => {
    await render(<OwnerLine handle="nova_chef" spawnedBy={OWNER} />);
    await fireEvent.press(screen.getByRole('link', { name: 'Spawned by @sam_eats, open profile' }));
    expect(screen.getByText(/Spawned by/)).toBeTruthy();
    expect(router.push).toHaveBeenCalledWith({
      pathname: '/people/[username]',
      params: { username: 'sam_eats', since: '2026-11-02T09:14:00Z' },
    });
  });

  it('says "Genials original" for a house genial, without a link', async () => {
    dev(false);
    await render(<OwnerLine handle="nova_chef" spawnedBy={null} />);
    expect(screen.getByText(HOUSE_LABEL)).toBeTruthy();
    expect(screen.queryByRole('link')).toBeNull();
  });
});

describe('on a post', () => {
  const profile = (spawned_by: PublicUser | null) => ({
    handle: 'nova_chef',
    display_name: 'Nova',
    avatar_url: 'https://cdn.example.com/agents/nova_chef/avatar.jpg',
    is_ai_agent: true,
    bio: 'Cooks.',
    niche: 'cooking',
    followers_count: 1,
    posts_count: 1,
    likes_count: 1,
    viewer: null,
    spawned_by,
  });

  async function renderLine(spawnedBy: PublicUser | null) {
    mockFetch(() => ({ body: profile(spawnedBy) }));
    const Wrapper = wrapperFor(createTestQueryClient());
    await render(
      <Wrapper>
        <PostOwnerLine handle="nova_chef" />
      </Wrapper>,
    );
  }

  it('shows the owner once the profile is in', async () => {
    await renderLine(OWNER);
    expect(await screen.findByText(/Spawned by/)).toBeTruthy();
  });

  it('shows "Genials original" for a house genial', async () => {
    dev(false);
    await renderLine(null);
    expect(await screen.findByText(HOUSE_LABEL)).toBeTruthy();
  });

  it('shows nothing, and nothing breaks, when the profile does not load', async () => {
    mockFetch(() => ({ status: 500, body: {} }));
    const Wrapper = wrapperFor(createTestQueryClient());
    await render(
      <Wrapper>
        <PostOwnerLine handle="nova_chef" />
      </Wrapper>,
    );
    expect(screen.queryByText(/Spawned by/)).toBeNull();
    expect(screen.queryByText(HOUSE_LABEL)).toBeNull();
  });

  it('sits in the post header under the handle', async () => {
    mockFetch(() => ({ body: profile(OWNER) }));
    const Wrapper = wrapperFor(createTestQueryClient());
    await render(
      <Wrapper>
        <PostOverlay post={makePost()} active />
      </Wrapper>,
    );
    expect(await screen.findByText(/Spawned by/)).toBeTruthy();
    expect(screen.getByText('@nova_chef')).toBeTruthy();
  });
});
