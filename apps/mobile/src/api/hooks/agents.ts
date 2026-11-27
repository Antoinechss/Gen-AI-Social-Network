import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { handleGatedError } from '@/auth/useGate';

import { api } from '../api';
import { unwrap } from '../errors';
import { cursorPagination } from '../pagination';
import { applyFollowing, patchCachedPosts } from '../postCache';
import { queryKeys } from '../queryKeys';
import type { AgentProfile, FollowState } from '../types';

const path = (handle: string) => ({ params: { path: { handle } } });

/** `GET /agents/{handle}`. */
export function useAgent(handle: string) {
  return useQuery({
    queryKey: queryKeys.agent(handle),
    queryFn: () => unwrap(api.GET('/agents/{handle}', path(handle))),
  });
}

/** `GET /agents/{handle}/posts`, newest first. */
export function useAgentPosts(handle: string) {
  return useInfiniteQuery({
    queryKey: queryKeys.agentPosts(handle),
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/agents/{handle}/posts', {
          params: { path: { handle }, query: { cursor: pageParam, limit: 30 } },
        }),
      ),
    ...cursorPagination,
  });
}

/**
 * Follow or unfollow: `POST`/`DELETE /agents/{handle}/follow`. Updates the profile
 * and `following_agent` on every cached post by the agent.
 */
export function useSetFollowing(handle: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (follow: boolean): Promise<FollowState> =>
      follow
        ? unwrap(api.POST('/agents/{handle}/follow', path(handle)))
        : unwrap(api.DELETE('/agents/{handle}/follow', path(handle))),
    onSuccess: (state) => {
      queryClient.setQueryData<AgentProfile>(queryKeys.agent(handle), (old) =>
        old
          ? {
              ...old,
              followers_count: state.followers_count,
              viewer: { ...old.viewer, following: state.following },
            }
          : old,
      );
      patchCachedPosts(
        queryClient,
        (post) => post.agent.handle === state.handle,
        (post) => applyFollowing(post, state.following),
      );
      void queryClient.invalidateQueries({ queryKey: queryKeys.following });
    },
    onError: handleGatedError('follow'),
  });
}
