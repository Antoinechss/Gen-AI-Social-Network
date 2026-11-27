import type { InfiniteData, QueryClient, QueryKey } from '@tanstack/react-query';

import type { Comment, CommentThread } from './types';

type ThreadPages = InfiniteData<{ items: CommentThread[]; next_cursor: string | null }>;
type ReplyPages = InfiniteData<{ items: Comment[]; next_cursor: string | null }>;

export type CommentCacheSnapshot = [QueryKey, unknown][];

const COMMENT_PREFIXES = [['comments'], ['replies']] as const;

/**
 * Applies `patch` to the comment with `commentId` wherever it is cached: as a
 * thread, in a thread's reply preview, or in a loaded page of replies.
 */
export function patchCachedComment(
  queryClient: QueryClient,
  commentId: string,
  patch: <T extends Comment>(comment: T) => T,
): void {
  const one = <T extends Comment>(c: T): T => (c.id === commentId ? patch(c) : c);
  queryClient.setQueriesData<ThreadPages>({ queryKey: ['comments'] }, (old) =>
    old
      ? {
          ...old,
          pages: old.pages.map((page) => ({
            ...page,
            items: page.items.map((thread) => ({
              ...one(thread),
              replies: thread.replies.map(one),
            })),
          })),
        }
      : old,
  );
  queryClient.setQueriesData<ReplyPages>({ queryKey: ['replies'] }, (old) =>
    old
      ? { ...old, pages: old.pages.map((page) => ({ ...page, items: page.items.map(one) })) }
      : old,
  );
}

export function snapshotComments(queryClient: QueryClient): CommentCacheSnapshot {
  return COMMENT_PREFIXES.flatMap((queryKey) => queryClient.getQueriesData({ queryKey }));
}

export function restoreComments(queryClient: QueryClient, snapshot: CommentCacheSnapshot): void {
  for (const [key, data] of snapshot) queryClient.setQueryData(key, data);
}

/** Optimistic result of liking (or unliking) a comment. */
export function applyCommentLike<T extends Comment>(comment: T, liked: boolean): T {
  const was = comment.viewer?.liked ?? false;
  return {
    ...comment,
    viewer: { liked },
    likes: Math.max(0, comment.likes + (liked ? 1 : 0) - (was ? 1 : 0)),
  };
}
