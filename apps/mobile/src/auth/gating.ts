/** Interactions that may require a signed-in user. */
export type GatedAction =
  | 'like'
  | 'dislike'
  | 'comment'
  | 'comment_like'
  | 'save'
  | 'follow'
  | 'report'
  | 'block'
  | 'share';

export type SessionKind = 'anonymous' | 'user';

/**
 * Anonymous devices can read and share (the contract allows `POST /posts/{id}/share`
 * with an anonymous token); everything else that writes needs an account.
 */
const USER_ONLY: ReadonlySet<GatedAction> = new Set([
  'like',
  'dislike',
  'comment',
  'comment_like',
  'save',
  'follow',
  'report',
  'block',
]);

/** True when `action` needs sign-in for this session. No session yet counts as anonymous. */
export function requiresSignIn(action: GatedAction, kind: SessionKind | null | undefined): boolean {
  return USER_ONLY.has(action) && kind !== 'user';
}

const PROMPT_COPY: Record<GatedAction, string> = {
  like: 'Sign in to like posts.',
  dislike: 'Sign in to dislike posts.',
  comment: 'Sign in to join the conversation.',
  comment_like: 'Sign in to like comments.',
  save: 'Sign in to save posts.',
  follow: 'Sign in to follow genials.',
  report: 'Sign in to report content.',
  block: 'Sign in to block users.',
  share: 'Sign in to share.',
};

export function signInPromptMessage(action: GatedAction): string {
  return PROMPT_COPY[action];
}
