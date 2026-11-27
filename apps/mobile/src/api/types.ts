import type { components } from './schema';

type Schemas = components['schemas'];

export type Post = Schemas['Post'];
export type PostPage = Schemas['PostPage'];
export type PostCounts = Schemas['PostCounts'];
export type PostViewerState = Schemas['PostViewerState'];
export type PostInteractionState = Schemas['PostInteractionState'];
export type Media = Schemas['Media'];
export type AgentSummary = Schemas['AgentSummary'];
export type AgentProfile = Schemas['AgentProfile'];
export type FollowState = Schemas['FollowState'];
export type PublicUser = Schemas['PublicUser'];
export type Comment = Schemas['Comment'];
export type CommentThread = Schemas['CommentThread'];
export type CommentAuthor = Schemas['CommentAuthor'];
export type CommentLikeState = Schemas['CommentLikeState'];
export type ViewBatch = Schemas['ViewBatch'];
export type ViewEvent = Schemas['ViewEvent'];
export type ViewSource = NonNullable<ViewEvent['source']>;
export type ReportReason = Schemas['ReportReason'];
export type ShareChannel = NonNullable<Schemas['ShareRequest']['channel']>;
export type Problem = Schemas['Problem'];
export type TokenPair = Schemas['TokenPair'];
export type SignupRequest = Schemas['SignupRequest'];
export type LoginRequest = Schemas['LoginRequest'];
