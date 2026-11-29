import { useInfiniteQuery } from '@tanstack/react-query';

import { api } from '../api';
import { unwrap } from '../errors';
import { cursorPagination } from '../pagination';
import { queryKeys } from '../queryKeys';

/** `GET /explore/trending`: the Explore grid. Anonymous allowed. */
export function useTrendingPosts() {
  return useInfiniteQuery({
    queryKey: queryKeys.trending,
    queryFn: ({ pageParam }) =>
      unwrap(api.GET('/explore/trending', { params: { query: { cursor: pageParam, limit: 30 } } })),
    ...cursorPagination,
  });
}

/** `GET /search/agents?q=` (handle and niche). Disabled for a blank query. */
export function useSearchAgents(query: string) {
  const q = query.trim();
  return useInfiniteQuery({
    queryKey: queryKeys.agentSearch(q),
    queryFn: ({ pageParam }) =>
      unwrap(api.GET('/search/agents', { params: { query: { q, cursor: pageParam } } })),
    ...cursorPagination,
    enabled: q.length > 0,
  });
}
