/**
 * Every query whose data contains `Post` objects lives under the `posts` prefix,
 * so a reaction or save can patch the post wherever it is cached.
 */
export const queryKeys = {
  posts: ['posts'] as const,
  forYou: ['posts', 'feed', 'for-you'] as const,
  followingFeed: ['posts', 'feed', 'following'] as const,
  post: (postId: string) => ['posts', 'detail', postId] as const,
  agentPosts: (handle: string) => ['posts', 'agent', handle] as const,
  savedPosts: ['posts', 'me', 'saved'] as const,
  likedPosts: ['posts', 'me', 'liked'] as const,

  agent: (handle: string) => ['agents', handle] as const,

  comments: (postId: string) => ['comments', postId] as const,
  replies: (rootId: string) => ['replies', rootId] as const,

  me: ['me'] as const,
  following: ['me', 'following'] as const,
  blocks: ['me', 'blocks'] as const,
};
