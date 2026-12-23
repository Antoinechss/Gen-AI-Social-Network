import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query';

import { selectUser, useAuthStore } from '@/auth/store';
import { handleGatedError } from '@/auth/useGate';
import { markEngaged } from '@/lib/engagement';
import { haptic } from '@/lib/haptics';
import { notifyError } from '@/lib/notify';

import { api } from '../api';
import {
  applyCommentLike,
  dropComment,
  patchCachedComment,
  pendingCommentId,
  putComment,
  restoreComments,
  snapshotComments,
  type CommentCacheSnapshot,
} from '../commentCache';
import { isRestricted, isSignInRequired, unwrap } from '../errors';
import { cursorPagination } from '../pagination';
import { patchCachedPost } from '../postCache';
import { queryKeys } from '../queryKeys';
import type { Comment, CommentLikeState } from '../types';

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

/**
 * `POST /posts/{id}/comments`; `replyTo` makes it a reply. The comment is in the list at once,
 * pending, takes the server's copy when it answers, and leaves again if it refuses. Never
 * retried by itself.
 */
export function useCreateComment(postId: string) {
  const queryClient = useQueryClient();
  const key = queryKeys.comments(postId);
  return useMutation<
    Comment,
    Error,
    { text: string; replyTo?: Comment | null },
    { pendingId: string }
  >({
    mutationFn: ({ text, replyTo }) =>
      unwrap(
        api.POST('/posts/{post_id}/comments', {
          params: { path: { post_id: postId } },
          body: { text, parent_id: replyTo?.id ?? null },
        }),
      ),
    onMutate: async ({ text, replyTo }) => {
      const pendingId = pendingCommentId();
      const user = selectUser(useAuthStore.getState());
      // Not while the first page is still loading: cancelling it would leave it unloaded.
      if (user && queryClient.getQueryData(key)) {
        await queryClient.cancelQueries({ queryKey: key });
        putComment(queryClient, postId, {
          id: pendingId,
          post_id: postId,
          root_id: replyTo?.root_id ?? pendingId,
          parent_id: replyTo?.id ?? null,
          reply_to: replyTo?.author ?? null,
          author: { type: 'human', user },
          text,
          deleted: false,
          reply_count: 0,
          likes: 0,
          viewer: { liked: false },
          created_at: new Date().toISOString(),
        });
      }
      return { pendingId };
    },
    onSuccess: (comment, _vars, context) => {
      markEngaged(postId);
      patchCachedPost(queryClient, postId, (post) => ({
        ...post,
        counts: { ...post.counts, comments: post.counts.comments + 1 },
      }));
      if (queryClient.getQueryData(key)) {
        putComment(queryClient, postId, comment, context.pendingId);
        // Not fetched again now (the list would re-rank under the reader), but next time.
        void queryClient.invalidateQueries({ queryKey: key, refetchType: 'none' });
      } else {
        void queryClient.invalidateQueries({ queryKey: key });
      }
    },
    onError: (error, _vars, context) => {
      if (context) dropComment(queryClient, postId, context.pendingId);
      if (isSignInRequired(error) || isRestricted(error)) handleGatedError('comment')(error);
      else notifyError(error, 'Comment not sent');
    },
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
