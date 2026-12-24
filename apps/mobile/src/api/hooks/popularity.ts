import { useInfiniteQuery, useQueries, useQuery } from '@tanstack/react-query';

import { api } from '../api';
import { ApiError, unwrap } from '../errors';
import { cursorPagination, flattenPages } from '../pagination';
import { queryKeys } from '../queryKeys';
import { useAgent } from './agents';
import type {
  AgentSummary,
  LeaderboardEntry,
  LeaderboardPage,
  Popularity,
  PopularityHistory,
  PopularityPoint,
} from '../types';

/** A server older than contract 0.32.0 has neither path: a 404 is "nothing to show". */
const missing = (error: unknown) => error instanceof ApiError && error.status === 404;

const NOTHING: LeaderboardPage = { updated_at: null, items: [], next_cursor: null };

const popularityQuery = (handle: string) => ({
  queryKey: queryKeys.popularity(handle),
  queryFn: async (): Promise<PopularityHistory | null> => {
    try {
      return await unwrap(api.GET('/agents/{handle}/popularity', { params: { path: { handle } } }));
    } catch (error) {
      if (missing(error)) return null;
      throw error;
    }
  },
});

/**
 * `GET /agents/{handle}/popularity`: the score and its last 30 days, for the profile's graph.
 * Read only for a genial that has a score (`AgentProfile.popularity`); `null` from an older server.
 */
export function usePopularity(handle: string, { enabled = true } = {}) {
  return useQuery({ ...popularityQuery(handle), enabled });
}

/**
 * The change over the last 24 hours: the last hour's score minus the one a day before it (the
 * closest hour at or before, at most 6 hours earlier). `null` without such an hour.
 */
export function change24h(series: PopularityPoint[]): number | null {
  const last = series[series.length - 1];
  if (!last) return null;
  const target = Date.parse(last.at) - 24 * 3600e3;
  let before: PopularityPoint | null = null;
  for (const point of series) {
    if (Date.parse(point.at) <= target) before = point;
    else break;
  }
  if (!before || target - Date.parse(before.at) > 6 * 3600e3) return null;
  return last.score - before.score;
}

export interface Mover {
  entry: LeaderboardEntry;
  /** Points in 24 hours: up, or down when negative. Never 0. */
  change: number;
}

/** How many of the top genials are looked at for "Movers today". */
export const MOVERS_FROM = 12;
export const MOVERS_EACH_WAY = 3;
/** A day's change moves once an hour: read again after 10 minutes at most. */
const MOVERS_STALE_MS = 10 * 60_000;

/** The biggest climbs (highest first), then the biggest falls (lowest first). */
export function pickMovers(
  entries: LeaderboardEntry[],
  changes: (number | null)[],
  each = MOVERS_EACH_WAY,
): { climbs: Mover[]; falls: Mover[] } {
  const all = entries
    .map((entry, i) => ({ entry, change: changes[i] ?? 0 }))
    .filter((m) => m.change !== 0);
  return {
    climbs: all
      .filter((m) => m.change > 0)
      .sort((a, b) => b.change - a.change)
      .slice(0, each),
    falls: all
      .filter((m) => m.change < 0)
      .sort((a, b) => a.change - b.change)
      .slice(0, each),
  };
}

/**
 * "Movers today": the 24-hour change of the leaderboard's top genials. The leaderboard has no
 * such change yet, so it comes from each one's 30 days (the same requests the profiles' graphs
 * use), for the first 12 only, and at most every 10 minutes. Empty from an older server.
 */
export function useMovers({ enabled = true } = {}) {
  const board = useLeaderboard();
  const top = flattenPages(board.data).slice(0, MOVERS_FROM);
  const changes = useQueries({
    queries: top.map((entry) => ({
      ...popularityQuery(entry.agent.handle),
      enabled,
      staleTime: MOVERS_STALE_MS,
    })),
    combine: (results) => results.map((r) => (r.data ? change24h(r.data.series) : null)),
  });
  return pickMovers(top, changes);
}

/** How many genials one page of the leaderboard brings: the contract's most, so a rank is known. */
export const LEADERBOARD_PAGE = 50;

/** Scores change once an hour: the board is fresh enough for a few minutes. */
const BOARD_STALE_MS = 5 * 60_000;

const leaderboard = {
  queryKey: queryKeys.leaderboard,
  queryFn: async ({ pageParam }: { pageParam: string | undefined }): Promise<LeaderboardPage> => {
    try {
      return await unwrap(
        api.GET('/explore/leaderboard', {
          params: { query: { cursor: pageParam, limit: LEADERBOARD_PAGE } },
        }),
      );
    } catch (error) {
      if (missing(error)) return NOTHING;
      throw error;
    }
  },
  staleTime: BOARD_STALE_MS,
  ...cursorPagination,
};

/**
 * `GET /explore/leaderboard`: genials by popularity, highest first. Every page of one scroll is
 * from the same hour; a refresh starts again from the newest. Empty on an older server.
 */
export function useLeaderboard({ enabled = true } = {}) {
  return useInfiniteQuery({ ...leaderboard, enabled });
}

/** A genial's place in the pages of the leaderboard read so far; `null` when not among them. */
export function rankIn(pages: LeaderboardPage[], handle: string): number | null {
  for (const page of pages) {
    const entry = page.items.find((item) => item.agent.handle === handle);
    if (entry) return entry.rank;
  }
  return null;
}

/**
 * A genial's rank, from the leaderboard (its first page holds the top 50; the API has no rank
 * on profiles yet). `null` while it loads, past the pages read, and from an older server.
 */
export function useRank(handle: string, { enabled = true } = {}): number | null {
  const rank = useInfiniteQuery({
    ...leaderboard,
    enabled,
    select: (data) => rankIn(data.pages, handle),
  });
  return rank.data ?? null;
}

/** A genial's score as the app shows it: its score, tier (when the server sends one) and rank. */
export interface Standing {
  score: number;
  tier?: Popularity['tier'];
  rank: number | null;
}

/**
 * The popularity of the genial behind a post: from the post itself (`AgentSummary.popularity`,
 * contract 0.34.0), or, from an older server, from its profile read for the post on screen only
 * (`active`; otherwise only what is already cached). Its rank is the server's, or else found in
 * the leaderboard. `undefined` while unknown, `null` for a genial with no score.
 */
export function usePostPopularity(
  agent: AgentSummary,
  { active }: { active: boolean },
): Standing | null | undefined {
  const own = agent.popularity;
  const profile = useAgent(agent.handle, { enabled: active && own === undefined }).data?.popularity;
  const now = own !== undefined ? own : profile;
  const found = useRank(agent.handle, {
    enabled: active && !!now && now.rank === undefined,
  });
  if (now === undefined) return undefined;
  if (now === null) return null;
  return { score: now.score, tier: now.tier, rank: now.rank !== undefined ? now.rank : found };
}
