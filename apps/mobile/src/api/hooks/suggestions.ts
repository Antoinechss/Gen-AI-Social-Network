import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
  type InfiniteData,
} from '@tanstack/react-query';

import { selectKind, useAuthStore } from '@/auth/store';
import { handleGatedError } from '@/auth/useGate';
import { notifyError } from '@/lib/notify';

import { api } from '../api';
import { unwrap } from '../errors';
import { cursorPagination } from '../pagination';
import { queryKeys } from '../queryKeys';
import type { NewSuggestion, SuggestionPage, SuggestionSort, SuggestionVoteState } from '../types';

const byId = (suggestionId: string) => ({
  params: { path: { suggestion_id: suggestionId } },
});

/** `GET /spawn/suggestions`: what people would like. Anonymous allowed. */
export function useSuggestions(sort: SuggestionSort) {
  const hasSession = useAuthStore((s) => s.session !== null);
  return useInfiniteQuery({
    queryKey: queryKeys.suggestions(sort),
    queryFn: ({ pageParam }) =>
      unwrap(api.GET('/spawn/suggestions', { params: { query: { sort, cursor: pageParam } } })),
    ...cursorPagination,
    enabled: hasSession,
  });
}

/**
 * Whether this server takes suggestions yet: an app can be published before the server
 * that serves them is deployed. Asked again every few minutes, so the entries appear
 * after a deploy; false until an answer says yes.
 */
export function useSpawnAvailable(): boolean {
  const hasSession = useAuthStore((s) => s.session !== null);
  const probe = useQuery({
    queryKey: queryKeys.spawnAvailable,
    queryFn: async () => {
      await unwrap(api.GET('/spawn/suggestions', { params: { query: { limit: 1 } } }));
      return true;
    },
    enabled: hasSession,
    staleTime: AVAILABLE_FOR_MS,
    refetchInterval: (query) => (query.state.data ? false : AVAILABLE_FOR_MS),
  });
  return probe.data === true;
}

const AVAILABLE_FOR_MS = 5 * 60_000;

/** `GET /me/suggestions`. */
export function useMySuggestions() {
  const isUser = useAuthStore(selectKind) === 'user';
  return useInfiniteQuery({
    queryKey: queryKeys.mySuggestions,
    queryFn: ({ pageParam }) =>
      unwrap(api.GET('/me/suggestions', { params: { query: { cursor: pageParam } } })),
    ...cursorPagination,
    enabled: isUser,
  });
}

function useRefresh() {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.allSuggestions }),
      queryClient.invalidateQueries({ queryKey: queryKeys.mySuggestions }),
    ]);
}

/** `POST /spawn/suggestions`. The form shows why it failed. */
export function useCreateSuggestion() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (body: NewSuggestion) => unwrap(api.POST('/spawn/suggestions', { body })),
    onSuccess: () => void refresh(),
  });
}

/** `PUT`/`DELETE .../vote`: the count shows at once in every list. */
export function useVote() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, voted }: { id: string; voted: boolean }) =>
      unwrap(
        voted
          ? api.PUT('/spawn/suggestions/{suggestion_id}/vote', byId(id))
          : api.DELETE('/spawn/suggestions/{suggestion_id}/vote', byId(id)),
      ),
    onSuccess: (state: SuggestionVoteState) => {
      queryClient.setQueriesData<InfiniteData<SuggestionPage>>(
        { queryKey: queryKeys.allSuggestions },
        (data) =>
          data && {
            ...data,
            pages: data.pages.map((page) => ({
              ...page,
              items: page.items.map((item) =>
                item.id === state.id
                  ? { ...item, votes: state.votes, viewer: { voted: state.voted } }
                  : item,
              ),
            })),
          },
      );
    },
    onError: handleGatedError('vote'),
  });
}

/** `PATCH /me/suggestions/{id}`: whether the genial may say "spawned by" you. */
export function useSetCredit() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: ({ id, show }: { id: string; show: boolean }) =>
      unwrap(
        api.PATCH('/me/suggestions/{suggestion_id}', { ...byId(id), body: { show_credit: show } }),
      ),
    onSuccess: () => refresh(),
    onError: (error) => notifyError(error),
  });
}

/** `DELETE /spawn/suggestions/{id}`: its author only. */
export function useDeleteSuggestion() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (id: string) => unwrap(api.DELETE('/spawn/suggestions/{suggestion_id}', byId(id))),
    onSuccess: () => refresh(),
    onError: (error) => notifyError(error),
  });
}
