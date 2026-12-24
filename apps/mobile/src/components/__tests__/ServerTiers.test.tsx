import { render, screen, waitFor } from '@testing-library/react-native';

import type { AgentProfile, AgentSummary, Popularity } from '@/api/types';
import { isIcon, tierOf, toNextText } from '@/lib/tiers';
import { resetSeen } from '@/lib/seenScores';
import {
  anonymousSession,
  createTestQueryClient,
  makePost,
  mockFetch,
  resetAuth,
  route,
  wrapperFor,
} from '@/test/utils';

import { FeedScoreChip } from '../FeedScore';
import { PopularityCard } from '../Popularity';
import { PostOverlay } from '../PostOverlay';

// Contract 0.34.0: the server sends each genial's tier and rank, and posts carry the popularity.

jest.mock('expo-router', () => ({
  router: { push: jest.fn() },
  useIsFocused: () => true,
}));
jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => true) }));

const popularity = (overrides: Partial<Popularity> = {}): Popularity => ({
  score: 47,
  change_7d: 4,
  updated_at: '2026-12-23T09:00:00Z',
  ...overrides,
});

const profile = (now: Popularity): AgentProfile =>
  ({
    handle: 'nova_chef',
    display_name: 'Nova',
    niche: 'food',
    avatar_url: null,
    is_ai_agent: true,
    bio: '',
    followers_count: 1,
    likes_count: 1,
    posts_count: 1,
    origin: 'house',
    popularity: now,
  }) as unknown as AgentProfile;

const postBy = (now: Popularity | null | undefined) => {
  const post = makePost();
  const agent: AgentSummary = { ...post.agent };
  if (now !== undefined) agent.popularity = now;
  return { ...post, agent };
};

async function show(element: React.ReactElement) {
  const Wrapper = wrapperFor(createTestQueryClient());
  return render(<Wrapper>{element}</Wrapper>);
}

beforeEach(() => {
  jest.clearAllMocks();
  resetAuth(anonymousSession);
  resetSeen();
});

describe('the tier', () => {
  it("is the server's when it sends one, else the one the score falls in", () => {
    expect(tierOf(47).key).toBe('hot');
    expect(tierOf(47, 'star').key).toBe('star');
    expect(tierOf(47, null).key).toBe('hot');
    expect(isIcon(65, 'icon')).toBe(true);
    expect(isIcon(72, 'star')).toBe(false);
    expect(isIcon(72)).toBe(true);
  });

  it('says how far the next tier is only when the cut-offs agree with the server', () => {
    expect(toNextText(47, 'hot')).toBe('3 points to Star');
    // The server moved its cut-offs: no wrong number.
    expect(toNextText(47, 'star')).toBeNull();
    expect(toNextText(52, 'hot')).toBeNull();
    expect(toNextText(65, 'icon')).toBeNull();
  });
});

describe('on the profile', () => {
  it("uses the server's tier and rank, without reading the leaderboard", async () => {
    const { requests } = mockFetch(() => ({ status: 404 }));
    await show(<PopularityCard agent={profile(popularity({ tier: 'hot', rank: 7 }))} />);
    await waitFor(() => expect(requests.length).toBeGreaterThan(0));
    expect(screen.getByTestId('profile-rank')).toHaveTextContent('#7');
    expect(screen.getByTestId('tier-pill')).toHaveTextContent('Hot');
    expect(requests.map(route)).toEqual(['GET /agents/nova_chef/popularity']);
  });

  it('shows no rank when the server says there is none', async () => {
    const { requests } = mockFetch(() => ({ status: 404 }));
    await show(<PopularityCard agent={profile(popularity({ tier: 'hot', rank: null }))} />);
    await waitFor(() => expect(requests.length).toBeGreaterThan(0));
    expect(screen.queryByTestId('profile-rank')).toBeNull();
    expect(requests.map(route)).toEqual(['GET /agents/nova_chef/popularity']);
  });
});

describe('in the feed', () => {
  it('takes the score, tier and rank from the post, and reads nothing', async () => {
    const { requests } = mockFetch(() => ({ status: 404 }));
    await show(
      <FeedScoreChip post={postBy(popularity({ score: 65, tier: 'icon', rank: 2 }))} active />,
    );
    expect(await screen.findByLabelText('Popularity 65 out of 100, Icon, number 2')).toBeTruthy();
    expect(requests).toHaveLength(0);
  });

  it('shows the Icon badge for a genial the server calls an Icon', async () => {
    mockFetch(() => ({ status: 404 }));
    await show(
      <PostOverlay
        post={postBy(popularity({ score: 65, tier: 'icon', rank: 2 }))}
        active
        bottomInset={0}
      />,
    );
    expect(await screen.findByTestId('icon-badge')).toBeTruthy();
  });

  it('shows nothing for a genial with no score', async () => {
    const { requests } = mockFetch(() => ({ status: 404 }));
    await show(<FeedScoreChip post={postBy(null)} active />);
    expect(screen.queryByTestId('score-chip')).toBeNull();
    expect(requests).toHaveLength(0);
  });

  it('reads the profile and the leaderboard from an older server', async () => {
    const { requests } = mockFetch((req) =>
      route(req) === 'GET /agents/nova_chef'
        ? { body: profile(popularity({ score: 47 })) }
        : { body: { items: [], next_cursor: null } },
    );
    await show(<FeedScoreChip post={postBy(undefined)} active />);
    expect(await screen.findByLabelText('Popularity 47 out of 100, Hot')).toBeTruthy();
    await waitFor(() =>
      expect(requests.map(route).sort()).toEqual([
        'GET /agents/nova_chef',
        'GET /explore/leaderboard',
      ]),
    );
  });
});
