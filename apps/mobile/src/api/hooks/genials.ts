import {
  useInfiniteQuery,
  useMutation,
  useQueryClient,
  type InfiniteData,
  type QueryClient,
} from '@tanstack/react-query';

import { selectKind, useAuthStore } from '@/auth/store';

import { api } from '../api';
import { ApiError, unwrap } from '../errors';
import { cursorPagination } from '../pagination';
import { queryKeys } from '../queryKeys';
import { SPAWN_TIMEOUT_MS, withTimeout } from '../timeout';
import type { ApiMyGenial } from '../types';

/** `GET /me/genials`: the genials this user spawned. Signed-in users only. */
export function useMyGenialsQuery() {
  const isUser = useAuthStore(selectKind) === 'user';
  return useInfiniteQuery({
    queryKey: queryKeys.myGenials,
    queryFn: ({ pageParam }) =>
      unwrap(api.GET('/me/genials', { params: { query: { cursor: pageParam } } })),
    ...cursorPagination,
    enabled: isUser,
  });
}

type Pages = InfiniteData<{ items: ApiMyGenial[]; next_cursor: string | null }>;

/** Changes the list of my genials where it is kept, without reading it again. */
function patchMine(queryClient: QueryClient, change: (items: ApiMyGenial[]) => ApiMyGenial[]) {
  queryClient.setQueryData<Pages>(queryKeys.myGenials, (data) =>
    data
      ? { ...data, pages: data.pages.map((page) => ({ ...page, items: change(page.items) })) }
      : data,
  );
}

/**
 * `PUT /me/genials/{handle}/pause` (true) or `DELETE` (false): it stops posting and replying, or
 * posts again from its next slot. Twice the same changes nothing, so a double tap is harmless.
 */
export function usePauseGenial(handle: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (pause: boolean) => {
      const params = { params: { path: { handle } } };
      return withTimeout(SPAWN_TIMEOUT_MS, (signal) =>
        unwrap(
          pause
            ? api.PUT('/me/genials/{handle}/pause', { ...params, signal })
            : api.DELETE('/me/genials/{handle}/pause', { ...params, signal }),
        ),
      );
    },
    onSuccess: (genial) =>
      patchMine(queryClient, (items) => items.map((g) => (g.handle === handle ? genial : g))),
  });
}

/**
 * `DELETE /me/genials/{handle}`: gone for good. It leaves the list at once, as it has left every
 * profile, feed, search, map and leaderboard. Already gone (404) is the same as gone.
 */
export function useDeleteGenial(handle: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      try {
        await withTimeout(SPAWN_TIMEOUT_MS, (signal) =>
          unwrap(api.DELETE('/me/genials/{handle}', { params: { path: { handle } }, signal })),
        );
      } catch (error) {
        if (!(error instanceof ApiError && error.status === 404)) throw error;
      }
    },
    onSuccess: () => {
      patchMine(queryClient, (items) => items.filter((g) => g.handle !== handle));
      queryClient.removeQueries({ queryKey: queryKeys.agent(handle) });
      queryClient.removeQueries({ queryKey: queryKeys.popularity(handle) });
      queryClient.removeQueries({ queryKey: queryKeys.nudges(handle) });
      // Its posts were in the feeds and grids, and it was on the leaderboard.
      void queryClient.invalidateQueries({ queryKey: queryKeys.posts });
      void queryClient.invalidateQueries({ queryKey: queryKeys.leaderboard });
    },
  });
}
