import type { InfiniteData, QueryClient, QueryKey } from '@tanstack/react-query';

import type { Comment, CommentThread } from './types';

type ThreadPages = InfiniteData<{ items: CommentThread[]; next_cursor: string | null }>;
type ReplyPages = InfiniteData<{ items: Comment[]; next_cursor: string | null }>;

export type CommentCacheSnapshot = [QueryKey, unknown][];

const PENDING = 'pending:';
let sent = 0;

/** A comment on its way to the server: shown faded, and nothing can be done to it yet. */
export const isPendingComment = (comment: { id: string }) => comment.id.startsWith(PENDING);

export const pendingCommentId = () => `${PENDING}${(sent += 1)}`;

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

/**
 * Puts a comment the viewer just sent into a post's cached threads: a new thread at the top,
 * where they can see it (the server ranks by likes, so it could be pages away), or a reply at
 * the end of its thread. With `replacing`, it takes that comment's place (the pending one).
 */
export function putComment(
  queryClient: QueryClient,
  postId: string,
  comment: Comment,
  replacing?: string,
): void {
  queryClient.setQueryData<ThreadPages>(['comments', postId], (old) => {
    if (!old) return old;
    const threads = old.pages.flatMap((page) => page.items);
    const known = threads.some(
      (thread) => thread.id === replacing || thread.replies.some((reply) => reply.id === replacing),
    );
    if (known) {
      return mapThreads(old, (thread) => ({
        ...(thread.id === replacing ? { ...thread, ...comment } : thread),
        replies: thread.replies.map((reply) => (reply.id === replacing ? comment : reply)),
      }));
    }
    // Read again meanwhile, and already there.
    if (threads.some((t) => t.id === comment.id || t.replies.some((r) => r.id === comment.id))) {
      return old;
    }
    if (comment.parent_id === null) {
      const thread = { ...comment, replies: [], replies_next_cursor: null };
      return {
        ...old,
        pages: old.pages.map((page, i) =>
          i === 0 ? { ...page, items: [thread, ...page.items] } : page,
        ),
      };
    }
    return mapThreads(old, (thread) =>
      thread.id === comment.root_id
        ? {
            ...thread,
            reply_count: thread.reply_count + 1,
            replies: [...thread.replies, comment],
          }
        : thread,
    );
  });
}

/** Takes a pending comment back out: the server didn't accept it. */
export function dropComment(queryClient: QueryClient, postId: string, commentId: string): void {
  queryClient.setQueryData<ThreadPages>(['comments', postId], (old) => {
    if (!old) return old;
    const without = {
      ...old,
      pages: old.pages.map((page) => ({
        ...page,
        items: page.items.filter((thread) => thread.id !== commentId),
      })),
    };
    return mapThreads(without, (thread) => {
      const replies = thread.replies.filter((reply) => reply.id !== commentId);
      return replies.length === thread.replies.length
        ? thread
        : { ...thread, reply_count: thread.reply_count - 1, replies };
    });
  });
}

function mapThreads(data: ThreadPages, map: (thread: CommentThread) => CommentThread): ThreadPages {
  return {
    ...data,
    pages: data.pages.map((page) => ({ ...page, items: page.items.map(map) })),
  };
}
