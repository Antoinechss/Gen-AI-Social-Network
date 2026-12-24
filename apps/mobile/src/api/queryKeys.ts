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
  /** Not under ['agents', handle]: that one holds an AgentProfile. */
  popularity: (handle: string) => ['popularity', handle] as const,
  leaderboard: ['leaderboard'] as const,
  leaderboardCities: ['leaderboard', 'cities'] as const,
  map: ['map'] as const,
  config: ['config'] as const,

  myGenials: ['me', 'genials'] as const,
  sparks: ['me', 'sparks'] as const,
  nudges: (handle: string) => ['me', 'nudges', handle] as const,
  spawn: (spawnId: string) => ['spawn', spawnId] as const,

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
