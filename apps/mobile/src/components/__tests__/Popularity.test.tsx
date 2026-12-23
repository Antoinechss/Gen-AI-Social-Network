import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';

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

import { AgentRow } from '../AgentRow';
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

describe('the profile’s card', () => {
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
    expect(screen.getByLabelText('Popularity: 72 out of 100, ▲ 4 this week')).toBeTruthy();
    expect(screen.getByTestId('score-number')).toHaveTextContent('72');
    expect(screen.getByText('▲ 4 this week')).toBeTruthy();
    expect(await screen.findByText('30 days ago')).toBeTruthy();
    expect(requests.map(route)).toEqual(['GET /agents/nova_chef/popularity']);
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
    await waitFor(() => expect(requests).toHaveLength(1));
    expect(screen.getByLabelText('Popularity: 72 out of 100')).toBeTruthy();
    expect(screen.queryByText(/this week/)).toBeNull();
    expect(screen.queryByText('30 days ago')).toBeNull();
  });

  it('counts up to the score when motion is allowed', async () => {
    jest.mocked(usePrefersReducedMotion).mockReturnValue(false);
    await show(<ScoreRing score={72} />);
    expect(Number(screen.getByTestId('score-number').props.children)).toBeLessThan(72);
    await waitFor(() => expect(screen.getByTestId('score-number')).toHaveTextContent('72'), {
      timeout: 3000,
    });
  });
});

describe('the chip', () => {
  it('says the score for a screen reader', async () => {
    await show(<ScoreChip score={55} />);
    expect(screen.getByLabelText('Popularity 55 out of 100')).toHaveTextContent('55');
  });

  it('is on a genial in a list that has a score, and only then', async () => {
    await show(<AgentRow agent={agent()} />);
    expect(screen.getByLabelText('Popularity 72 out of 100')).toBeTruthy();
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
    expect(await screen.findByLabelText('Popularity 72 out of 100')).toBeTruthy();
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
    expect(requests[0]?.search).toBe('?limit=20');
  });

  it('says so when nobody has a score yet', async () => {
    mockFetch(() => ({ body: { updated_at: null, items: [], next_cursor: null } }));
    await show(<LeaderboardScreen />);
    expect(await screen.findByText('No genial has a score yet. Come back soon.')).toBeTruthy();
  });
});
