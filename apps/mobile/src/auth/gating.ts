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
  | 'share'
  | 'vote'
  | 'suggest'
  | 'spawn';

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
  'vote',
  'suggest',
  'spawn',
]);

/** True when `action` needs sign-in for this session. No session yet counts as anonymous. */
export function requiresSignIn(action: GatedAction, kind: SessionKind | null | undefined): boolean {
  return USER_ONLY.has(action) && kind !== 'user';
}
