import { useEffect } from 'react';
import { Share } from 'react-native';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { handleGatedError } from '@/auth/useGate';
import { markEngaged } from '@/lib/engagement';
import { haptic } from '@/lib/haptics';
import { notifyError } from '@/lib/notify';

import { api } from '../api';
import { unwrap } from '../errors';
import {
  applyReaction,
  applySave,
  findCachedPost,
  patchCachedPost,
  restorePosts,
  snapshotPosts,
  type PostCacheSnapshot,
  type Reaction,
} from '../postCache';
import { queryKeys } from '../queryKeys';
import type { Post, PostInteractionState, ShareChannel } from '../types';

const path = (postId: string) => ({ params: { path: { post_id: postId } } });

/** `GET /posts/{post_id}`. Without an id (not known yet) it waits. */
export function usePost(postId: string) {
  const queryClient = useQueryClient();
  return useQuery({
    enabled: postId !== '',
    queryKey: queryKeys.post(postId),
    queryFn: () => unwrap(api.GET('/posts/{post_id}', path(postId))),
    // Reuse the copy already shown in a feed or grid instead of waiting on the network.
    initialData: () => findCachedPost(queryClient, postId),
  });
}

/** Reads a post ahead of a tap that would open it. */
export function usePrefetchPost(postId: string | undefined) {
  const queryClient = useQueryClient();
  useEffect(() => {
    if (!postId) return;
    void queryClient.prefetchQuery({
      queryKey: queryKeys.post(postId),
      queryFn: () => unwrap(api.GET('/posts/{post_id}', path(postId))),
    });
  }, [queryClient, postId]);
}

function withServerState(state: PostInteractionState) {
  return (post: Post): Post => ({ ...post, viewer: state.viewer, counts: state.counts });
}

/**
 * Like, dislike, or clear (`reaction: null`): `PUT`/`DELETE /posts/{id}/reaction`.
 * Optimistic across every cached copy of the post; rolled back on error.
 */
export function useSetReaction() {
  const queryClient = useQueryClient();
  return useMutation<
    PostInteractionState,
    Error,
    { postId: string; reaction: Reaction },
    { snapshot: PostCacheSnapshot }
  >({
    mutationFn: ({ postId, reaction }) =>
      reaction === null
        ? unwrap(api.DELETE('/posts/{post_id}/reaction', path(postId)))
        : unwrap(
            api.PUT('/posts/{post_id}/reaction', { ...path(postId), body: { type: reaction } }),
          ),
    onMutate: async ({ postId, reaction }) => {
      if (reaction === 'like') {
        haptic.tap();
        markEngaged(postId);
      } else haptic.select();
      await queryClient.cancelQueries({ queryKey: queryKeys.posts });
      const snapshot = snapshotPosts(queryClient);
      patchCachedPost(queryClient, postId, (post) => applyReaction(post, reaction));
      return { snapshot };
    },
    onError: (error, { reaction }, context) => {
      if (context) restorePosts(queryClient, context.snapshot);
      handleGatedError(reaction === 'dislike' ? 'dislike' : 'like')(error);
    },
    onSuccess: (state) => patchCachedPost(queryClient, state.post_id, withServerState(state)),
    onSettled: () => queryClient.invalidateQueries({ queryKey: queryKeys.likedPosts }),
  });
}

/** Save or unsave: `PUT`/`DELETE /posts/{id}/save`. Optimistic, like reactions. */
export function useSetSaved() {
  const queryClient = useQueryClient();
  return useMutation<
    PostInteractionState,
    Error,
    { postId: string; saved: boolean },
    { snapshot: PostCacheSnapshot }
  >({
    mutationFn: ({ postId, saved }) =>
      saved
        ? unwrap(api.PUT('/posts/{post_id}/save', path(postId)))
        : unwrap(api.DELETE('/posts/{post_id}/save', path(postId))),
    onMutate: async ({ postId, saved }) => {
      if (saved) {
        haptic.tap();
        markEngaged(postId);
      } else haptic.select();
      await queryClient.cancelQueries({ queryKey: queryKeys.posts });
      const snapshot = snapshotPosts(queryClient);
      patchCachedPost(queryClient, postId, (post) => applySave(post, saved));
      return { snapshot };
    },
    onError: (error, _vars, context) => {
      if (context) restorePosts(queryClient, context.snapshot);
      handleGatedError('save')(error);
    },
    onSuccess: (state) => patchCachedPost(queryClient, state.post_id, withServerState(state)),
    onSettled: () => queryClient.invalidateQueries({ queryKey: queryKeys.savedPosts }),
  });
}

/**
 * `POST /posts/{id}/share` (allowed for anonymous devices), then the OS share sheet.
 */
export function useSharePost() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ postId, channel }: { postId: string; channel?: ShareChannel }) => {
      const link = await unwrap(
        // `channel` is optional: the OS share sheet doesn't say where the link went.
        api.POST('/posts/{post_id}/share', { ...path(postId), body: channel ? { channel } : {} }),
      );
      patchCachedPost(queryClient, postId, (post) => ({
        ...post,
        counts: { ...post.counts, shares: post.counts.shares + 1 },
      }));
      await Share.share({ message: link.url, url: link.url });
      return link;
    },
    onError: (error) => notifyError(error, 'Could not share'),
  });
}
