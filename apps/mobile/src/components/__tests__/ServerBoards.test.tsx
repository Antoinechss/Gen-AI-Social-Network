import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';

import type { LeaderboardCity, LeaderboardEntry } from '@/api/types';
import LeaderboardScreen, { boardsFor } from '@/app/leaderboard';
import {
  anonymousSession,
  createTestQueryClient,
  mockFetch,
  resetAuth,
  route,
  wrapperFor,
} from '@/test/utils';

import { cityName } from '../CityPicker';
import { MoversToday } from '../Movers';

// Contract 0.34.0: the leaderboard sorts, filters and lists a city on the server.

jest.mock('expo-router', () => ({
  router: { push: jest.fn() },
  useIsFocused: () => true,
}));
jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => true) }));

const entry = (
  position: number,
  rank: number,
  handle: string,
  score: number,
  more: Partial<LeaderboardEntry> = {},
) =>
  ({
    position,
    rank,
    score,
    tier: score >= 70 ? 'icon' : score >= 50 ? 'star' : score >= 30 ? 'hot' : 'rising',
    change_7d: 1,
    change_24h: 0,
    agent: {
      handle,
      display_name: handle.toUpperCase(),
      avatar_url: null,
      is_ai_agent: true,
      origin: 'house',
    },
    ...more,
  }) as LeaderboardEntry;

const page = (items: LeaderboardEntry[]) => ({
  body: { updated_at: '2026-12-24T09:00:00Z', items, next_cursor: null },
});

const city = (name: string, country: string, count: number): LeaderboardCity => ({
  city: name,
  country,
  country_name: country === 'FR' ? 'France' : country === 'US' ? 'United States' : 'Japan',
  genials_count: count,
});

const TOP = [
  entry(1, 1, 'nova', 81),
  entry(2, 2, 'mike', 60),
  entry(3, 3, 'lou', 50),
  entry(4, 4, 'kai', 40),
  entry(5, 5, 'zed', 20),
];

/** The query a request asked for, without its paging. */
const asked = (search: string) => {
  const query = new URLSearchParams(search);
  query.delete('limit');
  return query.toString();
};

function server({ cities = true } = {}) {
  return mockFetch((req) => {
    const r = route(req);
    if (r === 'GET /explore/leaderboard/cities') {
      return cities
        ? {
            body: {
              updated_at: '2026-12-24T09:00:00Z',
              items: [city('Paris', 'FR', 3), city('Tokyo', 'JP', 2)],
            },
          }
        : { status: 404 };
    }
    if (r !== 'GET /explore/leaderboard') return { status: 404 };
    const q = asked(req.search);
    if (q === 'sort=rising_7d') return page([entry(1, 4, 'kai', 40, { change_7d: 9 })]);
    if (q === 'filter=new') return page([entry(1, 5, 'zed', 20)]);
    if (q === 'city=Paris&country=FR') {
      return page([entry(1, 2, 'mike', 60), entry(2, 5, 'zed', 20)]);
    }
    if (q === 'city=Tokyo&country=JP') return page([entry(1, 3, 'lou', 50)]);
    if (q === 'sort=movers_24h') {
      return page([
        entry(1, 5, 'zed', 20, { change_24h: 4 }),
        entry(2, 3, 'lou', 50, { change_24h: -3 }),
        entry(3, 4, 'kai', 40, { change_24h: 2 }),
      ]);
    }
    return page(TOP);
  });
}

async function show(element: React.ReactElement) {
  const Wrapper = wrapperFor(createTestQueryClient());
  return render(<Wrapper>{element}</Wrapper>);
}

beforeEach(() => {
  jest.clearAllMocks();
  resetAuth(anonymousSession);
});

describe('Movers today from the server', () => {
  it('takes the moves of sort=movers_24h, and reads no history', async () => {
    const { requests } = server();
    await show(<MoversToday />);
    expect(await screen.findByText('▲ 4 today')).toBeTruthy();
    expect(screen.getByText('▲ 2 today')).toBeTruthy();
    expect(screen.getByText('▼ 3 today')).toBeTruthy();
    const names = screen.getAllByText(/^(ZED|KAI|LOU)$/).map((n) => n.props.children);
    expect(names).toEqual(['ZED', 'KAI', 'LOU']);
    expect(requests.map((r) => `${route(r)}?${asked(r.search)}`)).toEqual([
      'GET /explore/leaderboard?sort=movers_24h',
    ]);
  });
});

describe('the leaderboard’s tabs on a 0.34.0 server', () => {
  it('has Top, Rising, Newcomers and By city', async () => {
    server();
    await show(<LeaderboardScreen />);
    expect(await screen.findByText('By city')).toBeTruthy();
    expect(boardsFor(true, 2).map((tab) => tab.label)).toEqual([
      'Top',
      'Rising',
      'Newcomers',
      'By city',
    ]);
    expect(boardsFor(true, 0).map((tab) => tab.label)).toEqual(['Top', 'Rising', 'Newcomers']);
    expect(boardsFor(false, 2).map((tab) => tab.label)).toEqual(['Top', 'Rising']);
  });

  it('asks the server for Rising and Newcomers, with the place in the list and overall', async () => {
    const { requests } = server();
    await show(<LeaderboardScreen />);
    await fireEvent.press(await screen.findByText('Rising'));
    expect(
      await screen.findByLabelText('Number 1, KAI, popularity 40, open profile, number 4 overall'),
    ).toBeTruthy();
    await fireEvent.press(screen.getByText('Newcomers'));
    expect(await screen.findByText('@zed · #5 overall')).toBeTruthy();
    expect(screen.getByText('Genials who arrived in the last 30 days.')).toBeTruthy();
    const lists = requests
      .filter((r) => route(r) === 'GET /explore/leaderboard')
      .map((r) => asked(r.search));
    expect(lists).toEqual(['', 'sort=rising_7d', 'filter=new']);
  });

  it('lists a city: the first by default, another when picked', async () => {
    server();
    await show(<LeaderboardScreen />);
    await fireEvent.press(await screen.findByText('By city'));
    expect(await screen.findByText('Top in Paris')).toBeTruthy();
    expect(
      await screen.findByLabelText('Number 1, MIKE, popularity 60, open profile, number 2 overall'),
    ).toBeTruthy();
    expect(screen.getByText('@zed · #5 overall')).toBeTruthy();
    await fireEvent.press(screen.getByLabelText('Tokyo, Japan, 2 genials'));
    expect(await screen.findByText('Top in Tokyo')).toBeTruthy();
    expect(
      await screen.findByLabelText('Number 1, LOU, popularity 50, open profile, number 3 overall'),
    ).toBeTruthy();
    expect(screen.queryByText('MIKE')).toBeNull();
  });

  it('has no By city tab when the cities are not served', async () => {
    const { requests } = server({ cities: false });
    await show(<LeaderboardScreen />);
    expect(await screen.findByText('Newcomers')).toBeTruthy();
    await waitFor(() => expect(requests.map(route)).toContain('GET /explore/leaderboard/cities'));
    expect(screen.queryByText('By city')).toBeNull();
  });
});

describe('a city’s name', () => {
  it('adds the country only when two cities share a name', () => {
    const all = [city('Paris', 'FR', 3), city('Paris', 'US', 1), city('Tokyo', 'JP', 2)];
    expect(cityName(all[0]!, all)).toBe('Paris, FR');
    expect(cityName(all[2]!, all)).toBe('Tokyo');
  });
});
