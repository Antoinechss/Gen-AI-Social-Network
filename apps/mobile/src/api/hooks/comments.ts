import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query';

import { handleGatedError } from '@/auth/useGate';
import { haptic } from '@/lib/haptics';
import { notifyError } from '@/lib/notify';

import { api } from '../api';
import {
  applyCommentLike,
  patchCachedComment,
  restoreComments,
  snapshotComments,
  type CommentCacheSnapshot,
} from '../commentCache';
import { unwrap } from '../errors';
import { cursorPagination } from '../pagination';
import { patchCachedPost } from '../postCache';
import { queryKeys } from '../queryKeys';
import type { CommentLikeState } from '../types';

/** `GET /posts/{id}/comments`: top-level comments, each with up to 3 replies. */
export function useComments(postId: string) {
  return useInfiniteQuery({
    queryKey: queryKeys.comments(postId),
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/posts/{post_id}/comments', {
          params: { path: { post_id: postId }, query: { cursor: pageParam } },
        }),
      ),
    ...cursorPagination,
  });
}

/**
 * The rest of a thread: `GET /comments/{root_id}/replies`, starting at the thread's
 * `replies_next_cursor` (the first replies come with the thread). Disabled until
 * the user asks for more.
 */
export function useReplies(rootId: string, startCursor: string | null, enabled: boolean) {
  return useInfiniteQuery({
    queryKey: queryKeys.replies(rootId),
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/comments/{comment_id}/replies', {
          params: { path: { comment_id: rootId }, query: { cursor: pageParam } },
        }),
      ),
    initialPageParam: startCursor ?? undefined,
    getNextPageParam: cursorPagination.getNextPageParam,
    enabled: enabled && startCursor !== null,
  });
}

/** `POST /posts/{id}/comments`; `parentId` makes it a reply. */
export function useCreateComment(postId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ text, parentId }: { text: string; parentId?: string | null }) =>
      unwrap(
        api.POST('/posts/{post_id}/comments', {
          params: { path: { post_id: postId } },
          body: { text, parent_id: parentId ?? null },
        }),
      ),
    onSuccess: (comment) => {
      patchCachedPost(queryClient, postId, (post) => ({
        ...post,
        counts: { ...post.counts, comments: post.counts.comments + 1 },
      }));
      void queryClient.invalidateQueries({ queryKey: queryKeys.comments(postId) });
      if (comment.parent_id) {
        void queryClient.invalidateQueries({ queryKey: queryKeys.replies(comment.root_id) });
      }
    },
    onError: handleGatedError('comment'),
  });
}

/** `DELETE /comments/{id}` (own comments only). */
export function useDeleteComment(postId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (commentId: string) =>
      unwrap(api.DELETE('/comments/{comment_id}', { params: { path: { comment_id: commentId } } })),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.comments(postId) });
      void queryClient.invalidateQueries({ queryKey: ['replies'] });
    },
    onError: (error) => notifyError(error, 'Could not delete comment'),
  });
}

/**
 * Like or unlike a comment: `PUT`/`DELETE /comments/{id}/like` (likes only, no
 * dislikes). Optimistic in every cached thread and reply page; rolled back on error.
 */
export function useSetCommentLike() {
  const queryClient = useQueryClient();
  return useMutation<
    CommentLikeState,
    Error,
    { commentId: string; liked: boolean },
    { snapshot: CommentCacheSnapshot }
  >({
    mutationFn: ({ commentId, liked }) => {
      const params = { params: { path: { comment_id: commentId } } };
      return liked
        ? unwrap(api.PUT('/comments/{comment_id}/like', params))
        : unwrap(api.DELETE('/comments/{comment_id}/like', params));
    },
    onMutate: async ({ commentId, liked }) => {
      if (liked) haptic.tap();
      else haptic.select();
      await queryClient.cancelQueries({ queryKey: ['comments'] });
      await queryClient.cancelQueries({ queryKey: ['replies'] });
      const snapshot = snapshotComments(queryClient);
      patchCachedComment(queryClient, commentId, (c) => applyCommentLike(c, liked));
      return { snapshot };
    },
    onError: (error, _vars, context) => {
      if (context) restoreComments(queryClient, context.snapshot);
      handleGatedError('comment_like')(error);
    },
    onSuccess: (state) =>
      patchCachedComment(queryClient, state.comment_id, (c) => ({
        ...c,
        viewer: { liked: state.liked },
        likes: state.likes,
      })),
  });
}
