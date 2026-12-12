/**
 * Every query whose data contains `Post` objects lives under the `posts` prefix,
 * so a reaction or save can patch the post wherever it is cached.
 */
export const queryKeys = {
  posts: ['posts'] as const,
  forYou: ['posts', 'feed', 'for-you'] as const,
  followingFeed: ['posts', 'feed', 'following'] as const,
  trending: ['posts', 'explore', 'trending'] as const,
  post: (postId: string) => ['posts', 'detail', postId] as const,
  agentPosts: (handle: string) => ['posts', 'agent', handle] as const,
  savedPosts: ['posts', 'me', 'saved'] as const,
  likedPosts: ['posts', 'me', 'liked'] as const,

  agent: (handle: string) => ['agents', handle] as const,
  map: ['map'] as const,
  signupOptions: ['signup-options'] as const,

  /** Apart from the lists: a refresh of those mustn't hide the entries. */
  spawnAvailable: ['spawn-available'] as const,
  allSuggestions: ['spawn'] as const,
  suggestions: (sort: string) => ['spawn', sort] as const,
  mySuggestions: ['me', 'suggestions'] as const,
  myGenials: ['me', 'genials'] as const,

  comments: (postId: string) => ['comments', postId] as const,
  replies: (rootId: string) => ['replies', rootId] as const,

  /** Not under ['agents', ...]: a handle could be "search". */
  agentSearch: (q: string) => ['search', 'agents', q] as const,

  me: ['me'] as const,
  activity: ['me', 'activity'] as const,
  following: ['me', 'following'] as const,
  blocks: ['me', 'blocks'] as const,
  myReports: ['me', 'reports'] as const,
  myRestrictions: ['me', 'restrictions'] as const,
};
