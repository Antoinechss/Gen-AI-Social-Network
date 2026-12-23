import { useInfiniteQuery, useQuery } from '@tanstack/react-query';

import { api } from '../api';
import { ApiError, unwrap } from '../errors';
import { cursorPagination } from '../pagination';
import { queryKeys } from '../queryKeys';
import type { LeaderboardPage, PopularityHistory } from '../types';

/** A server older than contract 0.32.0 has neither path: a 404 is "nothing to show". */
const missing = (error: unknown) => error instanceof ApiError && error.status === 404;

const NOTHING: LeaderboardPage = { updated_at: null, items: [], next_cursor: null };

/**
 * `GET /agents/{handle}/popularity`: the score and its last 30 days, for the profile's graph.
 * Read only for a genial that has a score (`AgentProfile.popularity`); `null` from an older server.
 */
export function usePopularity(handle: string, { enabled = true } = {}) {
  return useQuery({
    enabled,
    queryKey: queryKeys.popularity(handle),
    queryFn: async (): Promise<PopularityHistory | null> => {
      try {
        return await unwrap(
          api.GET('/agents/{handle}/popularity', { params: { path: { handle } } }),
        );
      } catch (error) {
        if (missing(error)) return null;
        throw error;
      }
    },
  });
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
export function useLeaderboard() {
  return useInfiniteQuery(leaderboard);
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
