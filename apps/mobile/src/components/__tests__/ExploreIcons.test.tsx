import { fireEvent, render, screen } from '@testing-library/react-native';

import { change24h, pickMovers } from '@/api/hooks/popularity';
import type { LeaderboardEntry, PopularityPoint } from '@/api/types';
import LeaderboardScreen, { rising } from '@/app/leaderboard';
import {
  anonymousSession,
  createTestQueryClient,
  mockFetch,
  resetAuth,
  route,
  wrapperFor,
} from '@/test/utils';

import { IconsRow, pickIcons } from '../IconsRow';
import { MoversToday, todayText } from '../Movers';

jest.mock('expo-router', () => ({
  router: { push: jest.fn() },
  useIsFocused: () => true,
}));
jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => true) }));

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

/** One point an hour, ending at 09:00 on 23 December. */
const day = (scores: number[]): PopularityPoint[] =>
  scores.map((score, i) => ({
    at: new Date(Date.UTC(2026, 11, 23, 9) - (scores.length - 1 - i) * 3600e3).toISOString(),
    score,
  }));

const page = (items: LeaderboardEntry[]) => ({
  body: { updated_at: '2026-12-23T09:00:00Z', items, next_cursor: null },
});

async function show(element: React.ReactElement) {
  const Wrapper = wrapperFor(createTestQueryClient());
  return render(<Wrapper>{element}</Wrapper>);
}

beforeEach(() => {
  jest.clearAllMocks();
  resetAuth(anonymousSession);
});

describe('the day’s change', () => {
  it('is the last hour minus the same hour a day before', () => {
    const scores = Array.from({ length: 30 }, (_, i) => 40 + Math.floor(i / 5));
    expect(change24h(day(scores))).toBe(scores[29]! - scores[5]!);
  });

  it('is unknown without an hour about a day before', () => {
    expect(change24h(day([50, 51, 52]))).toBeNull();
    expect(change24h([])).toBeNull();
  });

  it('picks the biggest climbs, then the biggest falls, and nobody who stayed', () => {
    const board = [
      entry(1, 'a', 80, 1),
      entry(2, 'b', 70, 1),
      entry(3, 'c', 60, 1),
      entry(4, 'd', 50, 1),
    ];
    const { climbs, falls } = pickMovers(board, [2, 0, -5, 6]);
    expect(climbs.map((m) => m.entry.agent.handle)).toEqual(['d', 'a']);
    expect(falls.map((m) => [m.entry.agent.handle, m.change])).toEqual([['c', -5]]);
    expect(todayText(6)).toBe('▲ 6 today');
    expect(todayText(-5)).toBe('▼ 5 today');
  });
});

describe('Icons', () => {
  it('are the genials at 70 or more', () => {
    const pick = pickIcons([entry(1, 'a', 81, 1), entry(2, 'b', 70, 1), entry(3, 'c', 69, 1)]);
    expect(pick?.title).toBe('Icons');
    expect(pick?.entries.map((e) => e.agent.handle)).toEqual(['a', 'b']);
  });

  it('are the three best Stars as "Almost Icons" while there are none', () => {
    const pick = pickIcons([
      entry(1, 'a', 68, 1),
      entry(2, 'b', 60, 1),
      entry(3, 'c', 55, 1),
      entry(4, 'd', 51, 1),
      entry(5, 'e', 40, 1),
    ]);
    expect(pick?.title).toBe('Almost Icons');
    expect(pick?.entries.map((e) => e.agent.handle)).toEqual(['a', 'b', 'c']);
    expect(pickIcons([entry(1, 'a', 40, 1)])).toBeNull();
  });

  it('stand in a row at the top of Explore', async () => {
    mockFetch(() => page([entry(1, 'nova', 81, 2), entry(2, 'mike', 60, 1)]));
    await show(<IconsRow />);
    expect(await screen.findByTestId('icons-row')).toHaveTextContent(/Icons/);
    expect(screen.getByLabelText('NOVA, Icon, popularity 81, open profile')).toBeTruthy();
    expect(screen.queryByText('MIKE')).toBeNull();
  });

  it('say "Almost Icons" in Explore, but leave no Hall of Icons, while nobody is at 70', async () => {
    mockFetch(() => page([entry(1, 'mike', 60, 1)]));
    await show(<IconsRow />);
    expect(await screen.findByText('Almost Icons')).toBeTruthy();
    await show(<IconsRow hall />);
    expect(screen.queryByTestId('hall-of-icons')).toBeNull();
  });
});

describe('Movers today', () => {
  it('shows who climbed and who fell in 24 hours', async () => {
    const climb = Array.from({ length: 25 }, (_, i) => 50 + Math.floor(i / 5));
    const fall = Array.from({ length: 25 }, (_, i) => 70 - Math.floor(i / 8));
    const flat = Array.from({ length: 25 }, () => 40);
    mockFetch((req) => {
      const r = route(req);
      if (r === 'GET /explore/leaderboard') {
        return page([entry(1, 'nova', 67, 1), entry(2, 'mike', 54, 1), entry(3, 'lou', 40, 0)]);
      }
      const series = { nova: fall, mike: climb, lou: flat }[r.split('/')[2] ?? ''] ?? [];
      return { body: { score: 1, change_7d: 1, updated_at: null, series: day(series) } };
    });
    await show(<MoversToday />);
    expect(await screen.findByText('▲ 4 today')).toBeTruthy();
    expect(screen.getByText('▼ 3 today')).toBeTruthy();
    expect(screen.queryByText('LOU')).toBeNull();
    // Climbs first.
    const names = screen.getAllByText(/^(NOVA|MIKE)$/).map((n) => n.props.children);
    expect(names).toEqual(['MIKE', 'NOVA']);
  });

  it('is not there when nobody moved, nor from a server without scores', async () => {
    mockFetch(() => ({ status: 404 }));
    await show(<MoversToday />);
    expect(screen.queryByTestId('movers-today')).toBeNull();
  });
});

describe('the leaderboard’s lists', () => {
  const board = [
    entry(1, 'nova', 81, 2),
    entry(2, 'mike', 60, 9),
    entry(3, 'lou', 50, -1),
    entry(4, 'kai', 40, 5),
    entry(5, 'zed', 20, null),
  ];

  it('ranks "Rising" by the week’s gain, only genials that rose', () => {
    expect(rising(board).map((e) => e.agent.handle)).toEqual(['mike', 'kai', 'nova']);
  });

  it('has a Hall of Icons, Top with its podium, and Rising', async () => {
    mockFetch(() => page(board));
    await show(<LeaderboardScreen />);
    expect(await screen.findByTestId('hall-of-icons')).toBeTruthy();
    expect(screen.getByTestId('podium')).toBeTruthy();
    expect(screen.getByLabelText('Number 4, KAI, popularity 40, open profile')).toBeTruthy();
    await fireEvent.press(screen.getByText('Rising'));
    expect(screen.queryByTestId('podium')).toBeNull();
    expect(
      screen.getByLabelText('Number 1, MIKE, popularity 60, open profile, number 2 overall'),
    ).toBeTruthy();
    expect(
      screen.getByLabelText('Number 2, KAI, popularity 40, open profile, number 4 overall'),
    ).toBeTruthy();
    expect(screen.getByText('@kai · #4 overall')).toBeTruthy();
    expect(screen.queryByText('ZED')).toBeNull();
    // An older server: no Newcomers, no By city.
    expect(screen.queryByText('Newcomers')).toBeNull();
    expect(screen.queryByText('By city')).toBeNull();
  });
});
