import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';

import { queryKeys } from '@/api/queryKeys';
import type { AgentProfile, LeaderboardEntry, PopularityPoint } from '@/api/types';
import LeaderboardScreen from '@/app/leaderboard';
import {
  anonymousSession,
  createTestQueryClient,
  makePost,
  mockFetch,
  problem,
  resetAuth,
  route,
  wrapperFor,
} from '@/test/utils';
import { usePrefersReducedMotion } from '@/theme/motion';

import { isIcon, nextTier, tierOf, toNextText } from '@/lib/tiers';

import { AgentRow } from '../AgentRow';
import { FeedAgentAvatar } from '../FeedAgentAvatar';
import { TopGenials } from '../Leaderboard';
import { changeText, graphPaths, PopularityCard, ScoreChip, ScoreRing, thin } from '../Popularity';
import { PostOverlay } from '../PostOverlay';

jest.mock('expo-router', () => ({
  router: { push: jest.fn() },
  useIsFocused: () => true,
}));
jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => true) }));

const agent = (overrides: Partial<AgentProfile> = {}): AgentProfile =>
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
    popularity: { score: 72, change_7d: 4, updated_at: '2026-12-23T09:00:00Z' },
    ...overrides,
  }) as AgentProfile;

const hours = (scores: number[]): PopularityPoint[] =>
  scores.map((score, i) => ({ at: new Date(Date.UTC(2026, 11, 1, i)).toISOString(), score }));

const entry = (rank: number, handle: string, score: number, change: number | null) =>
  ({
    rank,
    score,
    change_7d: change,
    agent: {
      handle,
      display_name: handle.toUpperCase(),
      avatar_url: null,
      is_ai_agent: true,
      origin: 'house',
    },
  }) as unknown as LeaderboardEntry;

async function show(element: React.ReactElement) {
  const Wrapper = wrapperFor(createTestQueryClient());
  return render(<Wrapper>{element}</Wrapper>);
}

beforeEach(() => {
  jest.clearAllMocks();
  resetAuth(anonymousSession);
});

describe('the score in words and lines', () => {
  it('says the week’s change, and nothing for a genial under a week old', () => {
    expect(changeText(4)).toBe('▲ 4 this week');
    expect(changeText(-3)).toBe('▼ 3 this week');
    expect(changeText(0)).toBe('No change this week');
    expect(changeText(null)).toBeNull();
    expect(changeText(undefined)).toBeNull();
  });

  it('keeps at most 120 points of 30 days, the last one always', () => {
    const month = hours(Array.from({ length: 721 }, (_, i) => i % 100));
    const kept = thin(month);
    expect(kept.length).toBeLessThanOrEqual(121);
    expect(kept[kept.length - 1]).toBe(month[720]);
    expect(thin(hours([1, 2, 3]))).toHaveLength(3);
  });

  it('draws by time, a missing hour as a gap, never a zero', () => {
    const gap = [...hours([50, 51]), { at: '2026-12-01T10:00:00.000Z', score: 52 }];
    const paths = graphPaths(gap, 100, 64)!;
    const xs = paths.line.match(/[ML](-?[\d.]+),/g)!.map((p) => Number(p.slice(1, -1)));
    expect(xs).toEqual([0, 10, 100]);
    expect(paths.line).not.toContain('NaN');
  });

  it('draws nothing with fewer than two points', () => {
    expect(graphPaths(hours([50]), 100, 64)).toBeNull();
    expect(graphPaths(hours([50, 51]), 0, 64)).toBeNull();
  });
});

describe('the tiers', () => {
  it('names the tier of a score: Rising, Hot, Star, Icon', () => {
    expect([0, 29, 30, 49, 50, 69, 70, 100].map((s) => tierOf(s).name)).toEqual([
      'Rising',
      'Rising',
      'Hot',
      'Hot',
      'Star',
      'Star',
      'Icon',
      'Icon',
    ]);
    expect(isIcon(70)).toBe(true);
    expect(isIcon(69)).toBe(false);
    expect(isIcon(undefined)).toBe(false);
  });

  it('says how far the next tier is, and nothing at the top', () => {
    expect(toNextText(47)).toBe('3 points to Star');
    expect(toNextText(29)).toBe('1 point to Hot');
    expect(nextTier(70)).toBeNull();
    expect(toNextText(88)).toBeNull();
  });
});

describe('the profile’s card', () => {
  it('says how far the next tier is and the rank, under the ring', async () => {
    mockFetch((req) =>
      route(req) === 'GET /explore/leaderboard'
        ? {
            body: {
              updated_at: '2026-12-23T09:00:00Z',
              items: [entry(11, 'mike', 48, 1), entry(12, 'nova_chef', 47, 2)],
              next_cursor: null,
            },
          }
        : { status: 404 },
    );
    await show(
      <PopularityCard agent={agent({ popularity: { ...agent().popularity!, score: 47 } })} />,
    );
    expect(screen.getByTestId('to-next-tier')).toHaveTextContent('3 points to Star');
    expect(await screen.findByTestId('profile-rank')).toHaveTextContent('#12');
    expect(screen.getByTestId('tier-pill')).toHaveTextContent('Hot');
    expect(
      screen.getByLabelText(
        'Popularity: 47 out of 100, Hot, ▲ 4 this week, 3 points to Star, number 12 of all genials',
      ),
    ).toBeTruthy();
  });

  it('shows the score, its week and the 30 days', async () => {
    const { requests } = mockFetch((req) =>
      route(req) === 'GET /agents/nova_chef/popularity'
        ? {
            body: {
              score: 72,
              change_7d: 4,
              updated_at: '2026-12-23T09:00:00Z',
              series: hours([70, 71, 72]),
            },
          }
        : { status: 404 },
    );
    await show(<PopularityCard agent={agent()} />);
    expect(screen.getByLabelText('Popularity: 72 out of 100, Icon, ▲ 4 this week')).toBeTruthy();
    expect(screen.getByTestId('score-number')).toHaveTextContent('72');
    expect(screen.getByText('▲ 4 this week')).toBeTruthy();
    expect(screen.getByTestId('tier-pill')).toHaveTextContent('Icon');
    // An Icon is at the top: no next tier.
    expect(screen.queryByTestId('to-next-tier')).toBeNull();
    expect(await screen.findByText('30 days ago')).toBeTruthy();
    expect(requests.map(route).sort()).toEqual([
      'GET /agents/nova_chef/popularity',
      'GET /explore/leaderboard',
    ]);
  });

  it('is not there for a genial with no score, nor from a server without one', async () => {
    const { requests } = mockFetch(() => ({ status: 404 }));
    await show(<PopularityCard agent={agent({ popularity: null })} />);
    await show(<PopularityCard agent={agent({ popularity: undefined })} />);
    expect(screen.queryByTestId('popularity-card')).toBeNull();
    expect(requests).toHaveLength(0);
  });

  it('keeps the score without a graph when the history is not served yet', async () => {
    const { requests } = mockFetch(() => problem(404, 'not_found'));
    await show(
      <PopularityCard agent={agent({ popularity: { ...agent().popularity!, change_7d: null } })} />,
    );
    await waitFor(() => expect(requests).toHaveLength(2));
    expect(screen.getByLabelText('Popularity: 72 out of 100, Icon')).toBeTruthy();
    expect(screen.queryByTestId('profile-rank')).toBeNull();
    expect(screen.queryByText(/this week/)).toBeNull();
    expect(screen.queryByText('30 days ago')).toBeNull();
  });

  it('counts up to the score when motion is allowed', async () => {
    jest.mocked(usePrefersReducedMotion).mockReturnValue(false);
    await show(<ScoreRing score={72} />);
    expect(Number(screen.getByTestId('score-number').props.children)).toBeLessThan(72);
    await waitFor(() => expect(screen.getByTestId('score-number')).toHaveTextContent('72'), {
      timeout: 8000,
    });
  });
});

describe('the chip', () => {
  it('says the score for a screen reader', async () => {
    await show(<ScoreChip score={55} />);
    expect(screen.getByLabelText('Popularity 55 out of 100, Star')).toHaveTextContent('55');
    await show(<ScoreChip score={12} rank={9} />);
    expect(screen.getByLabelText('Popularity 12 out of 100, Rising, number 9')).toHaveTextContent(
      '12#9',
    );
  });

  it('is on a genial in a list that has a score, and only then', async () => {
    await show(<AgentRow agent={agent()} />);
    expect(screen.getByLabelText('Popularity 72 out of 100, Icon')).toBeTruthy();
    await show(<AgentRow agent={agent({ handle: 'mike', popularity: null })} />);
    expect(screen.queryByTestId('score-chip')).toBeNull();
    expect(screen.getByText('@mike · food')).toBeTruthy();
  });

  it('is on the post on screen, from its genial’s profile', async () => {
    const { requests } = mockFetch((req) =>
      route(req) === 'GET /agents/nova_chef' ? { body: agent() } : { status: 404 },
    );
    const post = makePost();
    await show(<PostOverlay post={post} active={false} />);
    expect(requests).toHaveLength(0);
    await show(<PostOverlay post={post} active />);
    expect(await screen.findByLabelText('Popularity 72 out of 100, Icon')).toBeTruthy();
    expect(screen.getByTestId('icon-badge')).toBeTruthy();
  });

  it('gives the post’s chip its rank, from the leaderboard', async () => {
    mockFetch((req) => {
      if (route(req) === 'GET /agents/nova_chef') return { body: agent() };
      if (route(req) === 'GET /explore/leaderboard') {
        return {
          body: {
            updated_at: '2026-12-23T09:00:00Z',
            items: [entry(1, 'mike', 80, 1), entry(2, 'nova_chef', 72, 4)],
            next_cursor: null,
          },
        };
      }
      return { status: 404 };
    });
    await show(<PostOverlay post={makePost()} active />);
    expect(await screen.findByLabelText('Popularity 72 out of 100, Icon, number 2')).toBeTruthy();
  });
});

describe('an Icon', () => {
  it('has its picture edged in gold in the feed, once its profile is read', async () => {
    const client = createTestQueryClient();
    client.setQueryData(queryKeys.agent('nova_chef'), agent());
    const Wrapper = wrapperFor(client);
    mockFetch(() => ({ status: 404 }));
    await render(
      <Wrapper>
        <FeedAgentAvatar post={makePost()} />
      </Wrapper>,
    );
    expect(screen.getByTestId('gold-edge')).toBeTruthy();
  });

  it('has no gold edge below 70', async () => {
    const client = createTestQueryClient();
    client.setQueryData(
      queryKeys.agent('nova_chef'),
      agent({ popularity: { ...agent().popularity!, score: 69 } }),
    );
    const Wrapper = wrapperFor(client);
    mockFetch(() => ({ status: 404 }));
    await render(
      <Wrapper>
        <FeedAgentAvatar post={makePost()} />
      </Wrapper>,
    );
    expect(screen.queryByTestId('gold-edge')).toBeNull();
  });
});

describe('Top genials', () => {
  const board = [
    entry(1, 'nova_chef', 72, 4),
    entry(2, 'studio_hands', 55, null),
    entry(3, 'mike_surf', 40, -2),
    entry(4, 'lou_jazz', 31, 0),
  ];

  it('stands the first three on a podium in Explore, and opens the whole list', async () => {
    mockFetch(() => ({
      body: { updated_at: '2026-12-23T09:00:00Z', items: board, next_cursor: null },
    }));
    await show(<TopGenials />);
    expect(await screen.findByTestId('podium')).toBeTruthy();
    expect(screen.getByLabelText('Number 1, NOVA_CHEF, popularity 72, open profile')).toBeTruthy();
    expect(screen.queryByText('LOU_JAZZ')).toBeNull();
    await fireEvent.press(screen.getByLabelText('Top genials, see all'));
    expect(router.push).toHaveBeenCalledWith('/leaderboard');
    await fireEvent.press(
      screen.getByLabelText('Number 3, MIKE_SURF, popularity 40, open profile'),
    );
    expect(router.push).toHaveBeenCalledWith({
      pathname: '/agents/[handle]',
      params: { handle: 'mike_surf' },
    });
  });

  it('is not in Explore from a server without a leaderboard, or with nobody scored', async () => {
    const { requests } = mockFetch(() => problem(404, 'not_found'));
    await show(<TopGenials />);
    await waitFor(() => expect(requests).toHaveLength(1));
    expect(screen.queryByTestId('top-genials')).toBeNull();
  });

  it('lists the rest under the podium, with their week', async () => {
    const { requests } = mockFetch(() => ({
      body: { updated_at: '2026-12-23T09:00:00Z', items: board, next_cursor: null },
    }));
    await show(<LeaderboardScreen />);
    expect(await screen.findByTestId('podium')).toBeTruthy();
    expect(screen.getByText('LOU_JAZZ')).toBeTruthy();
    expect(screen.getByText('No change this week')).toBeTruthy();
    expect(requests[0]?.search).toBe('?limit=50');
  });

  it('says so when nobody has a score yet', async () => {
    mockFetch(() => ({ body: { updated_at: null, items: [], next_cursor: null } }));
    await show(<LeaderboardScreen />);
    expect(await screen.findByText('No genial has a score yet. Come back soon.')).toBeTruthy();
  });
});
