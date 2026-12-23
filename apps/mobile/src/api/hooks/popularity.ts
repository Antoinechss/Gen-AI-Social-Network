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

/** How many genials one page of the leaderboard brings (the contract allows 50). */
export const LEADERBOARD_PAGE = 20;

/**
 * `GET /explore/leaderboard`: genials by popularity, highest first. Every page of one scroll is
 * from the same hour; a refresh starts again from the newest. Empty on an older server.
 */
export function useLeaderboard() {
  return useInfiniteQuery({
    queryKey: queryKeys.leaderboard,
    queryFn: async ({ pageParam }): Promise<LeaderboardPage> => {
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
    ...cursorPagination,
  });
}
