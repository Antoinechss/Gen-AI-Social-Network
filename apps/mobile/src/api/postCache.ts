import type { InfiniteData, QueryClient, QueryKey } from '@tanstack/react-query';

import { queryKeys } from './queryKeys';
import type { Post, PostPage, PostViewerState } from './types';

type PostQueryData = Post | InfiniteData<PostPage>;

const NO_VIEWER: PostViewerState = {
  liked: false,
  disliked: false,
  saved: false,
  following_agent: false,
};

/** Applies `patch` to the post with `postId` in every cached feed, list and detail. */
export function patchCachedPost(
  queryClient: QueryClient,
  postId: string,
  patch: (post: Post) => Post,
): void {
  patchCachedPosts(queryClient, (post) => post.id === postId, patch);
}

/** Applies `patch` to every cached post matching `match`. */
export function patchCachedPosts(
  queryClient: QueryClient,
  match: (post: Post) => boolean,
  patch: (post: Post) => Post,
): void {
  queryClient.setQueriesData<PostQueryData>({ queryKey: queryKeys.posts }, (old) => {
    if (!old) return old;
    if ('pages' in old) {
      return {
        ...old,
        pages: old.pages.map((page) => ({
          ...page,
          items: page.items.map((post) => (match(post) ? patch(post) : post)),
        })),
      };
    }
    return match(old) ? patch(old) : old;
  });
}

export type PostCacheSnapshot = [QueryKey, PostQueryData | undefined][];

export function snapshotPosts(queryClient: QueryClient): PostCacheSnapshot {
  return queryClient.getQueriesData<PostQueryData>({ queryKey: queryKeys.posts });
}

export function restorePosts(queryClient: QueryClient, snapshot: PostCacheSnapshot): void {
  for (const [key, data] of snapshot) queryClient.setQueryData(key, data);
}

export type Reaction = 'like' | 'dislike' | null;

export function currentReaction(post: Post): Reaction {
  if (post.viewer?.liked) return 'like';
  if (post.viewer?.disliked) return 'dislike';
  return null;
}

/** Optimistic result of setting (or clearing, with null) the viewer's reaction. */
export function applyReaction(post: Post, next: Reaction): Post {
  const viewer = post.viewer ?? NO_VIEWER;
  return {
    ...post,
    viewer: { ...viewer, liked: next === 'like', disliked: next === 'dislike' },
    counts: {
      ...post.counts,
      likes: Math.max(0, post.counts.likes - (viewer.liked ? 1 : 0) + (next === 'like' ? 1 : 0)),
      dislikes: Math.max(
        0,
        post.counts.dislikes - (viewer.disliked ? 1 : 0) + (next === 'dislike' ? 1 : 0),
      ),
    },
  };
}

/** Optimistic result of saving or unsaving. */
export function applySave(post: Post, saved: boolean): Post {
  const viewer = post.viewer ?? NO_VIEWER;
  const delta = (saved ? 1 : 0) - (viewer.saved ? 1 : 0);
  return {
    ...post,
    viewer: { ...viewer, saved },
    counts: { ...post.counts, saves: Math.max(0, post.counts.saves + delta) },
  };
}

/** The viewer now (un)follows the post's agent; anonymous posts (`viewer: null`) are left alone. */
export function applyFollowing(post: Post, following: boolean): Post {
  return post.viewer ? { ...post, viewer: { ...post.viewer, following_agent: following } } : post;
}

/** The post with `postId` from any cached feed, list or detail (e.g. as initialData). */
export function findCachedPost(queryClient: QueryClient, postId: string): Post | undefined {
  for (const [, data] of queryClient.getQueriesData<PostQueryData>({ queryKey: queryKeys.posts })) {
    if (!data) continue;
    if ('pages' in data) {
      for (const page of data.pages) {
        const post = page.items.find((item) => item.id === postId);
        if (post) return post;
      }
    } else if (data.id === postId) {
      return data;
    }
  }
  return undefined;
}
