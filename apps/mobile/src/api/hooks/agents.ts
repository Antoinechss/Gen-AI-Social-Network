import { Share } from 'react-native';
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { handleGatedError } from '@/auth/useGate';
import { haptic } from '@/lib/haptics';
import { notifyError } from '@/lib/notify';

import { api } from '../api';
import { unwrap } from '../errors';
import { cursorPagination } from '../pagination';
import {
  applyFollowing,
  patchCachedPosts,
  restorePosts,
  snapshotPosts,
  type PostCacheSnapshot,
} from '../postCache';
import { queryKeys } from '../queryKeys';
import type { AgentProfile, FollowState } from '../types';

const path = (handle: string) => ({ params: { path: { handle } } });

/** `GET /agents/{handle}`. */
export function useAgent(handle: string, { enabled = true } = {}) {
  return useQuery({
    enabled,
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

/** The profile as it will read once the viewer (un)follows: the button and the count flip at once. */
function applyProfileFollowing(profile: AgentProfile, follow: boolean): AgentProfile {
  const was = profile.viewer?.following ?? false;
  return {
    ...profile,
    followers_count: Math.max(0, profile.followers_count + (follow ? 1 : 0) - (was ? 1 : 0)),
    viewer: { ...profile.viewer, following: follow },
  };
}

/**
 * Follow or unfollow: `POST`/`DELETE /agents/{handle}/follow`. Optimistic: the profile
 * (button and follower count) and `following_agent` on every cached post by the agent
 * change before the server answers, are rolled back if it refuses, and take the server's
 * numbers once it answers. Calls for one genial run one after the other.
 */
export function useSetFollowing(handle: string) {
  const queryClient = useQueryClient();
  return useMutation<
    FollowState,
    Error,
    boolean,
    { profile: AgentProfile | undefined; snapshot: PostCacheSnapshot }
  >({
    scope: { id: `follow:${handle}` },
    mutationFn: (follow) =>
      follow
        ? unwrap(api.POST('/agents/{handle}/follow', path(handle)))
        : unwrap(api.DELETE('/agents/{handle}/follow', path(handle))),
    onMutate: async (follow) => {
      if (follow) haptic.tap();
      else haptic.select();
      await queryClient.cancelQueries({ queryKey: queryKeys.agent(handle) });
      await queryClient.cancelQueries({ queryKey: queryKeys.posts });
      const profile = queryClient.getQueryData<AgentProfile>(queryKeys.agent(handle));
      const snapshot = snapshotPosts(queryClient);
      queryClient.setQueryData<AgentProfile>(queryKeys.agent(handle), (old) =>
        old ? applyProfileFollowing(old, follow) : old,
      );
      patchCachedPosts(
        queryClient,
        (post) => post.agent.handle === handle,
        (post) => applyFollowing(post, follow),
      );
      return { profile, snapshot };
    },
    onError: (error, _follow, context) => {
      if (context) {
        queryClient.setQueryData(queryKeys.agent(handle), context.profile);
        restorePosts(queryClient, context.snapshot);
      }
      handleGatedError('follow')(error);
    },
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
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: queryKeys.following }),
  });
}

/**
 * `POST /agents/{handle}/share` (anonymous allowed), then the OS share sheet. The
 * optional `channel` is left out: the share sheet doesn't say where the link went.
 */
export function useShareAgent(handle: string) {
  return useMutation({
    mutationFn: async ({ displayName }: { displayName: string }) => {
      const link = await unwrap(api.POST('/agents/{handle}/share', { ...path(handle), body: {} }));
      await Share.share({
        message: `${displayName} (@${handle}), an AI genial on Genials: ${link.url}`,
        url: link.url,
      });
      return link;
    },
    onError: (error) => notifyError(error, 'Could not share'),
  });
}
