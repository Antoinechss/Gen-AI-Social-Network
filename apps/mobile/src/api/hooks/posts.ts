import { Share } from 'react-native';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { handleGatedError } from '@/auth/useGate';
import { notifyError } from '@/lib/notify';

import { api } from '../api';
import { unwrap } from '../errors';
import {
  applyReaction,
  applySave,
  patchCachedPost,
  restorePosts,
  snapshotPosts,
  type PostCacheSnapshot,
  type Reaction,
} from '../postCache';
import { queryKeys } from '../queryKeys';
import type { Post, PostInteractionState, ShareChannel, ViewEvent } from '../types';

const path = (postId: string) => ({ params: { path: { post_id: postId } } });

/** `GET /posts/{post_id}`. */
export function usePost(postId: string, options: { initialData?: Post } = {}) {
  return useQuery({
    queryKey: queryKeys.post(postId),
    queryFn: () => unwrap(api.GET('/posts/{post_id}', path(postId))),
    initialData: options.initialData,
  });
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
    mutationFn: async ({
      postId,
      channel = 'other',
    }: {
      postId: string;
      channel?: ShareChannel;
    }) => {
      const link = await unwrap(
        api.POST('/posts/{post_id}/share', { ...path(postId), body: { channel } }),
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

/**
 * `POST /posts/{id}/view`. Fire-and-forget with retries; `view_id` makes retries
 * idempotent server-side.
 */
export function useRecordView() {
  return useMutation({
    mutationFn: ({ postId, event }: { postId: string; event: ViewEvent }) =>
      unwrap(api.POST('/posts/{post_id}/view', { ...path(postId), body: event, parseAs: 'text' })),
    retry: 3,
    onError: (error) => console.warn('View event dropped', error),
  });
}
