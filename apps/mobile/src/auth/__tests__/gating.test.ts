import { requiresSignIn, type GatedAction } from '../gating';

const USER_ONLY: GatedAction[] = [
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
];

describe('requiresSignIn', () => {
  it.each(USER_ONLY)('%s needs an account when anonymous', (action) => {
    expect(requiresSignIn(action, 'anonymous')).toBe(true);
  });

  it.each(USER_ONLY)('%s is allowed for signed-in users', (action) => {
    expect(requiresSignIn(action, 'user')).toBe(false);
  });

  it('lets anonymous devices share', () => {
    expect(requiresSignIn('share', 'anonymous')).toBe(false);
  });

  it('treats a missing session as anonymous', () => {
    expect(requiresSignIn('like', null)).toBe(true);
    expect(requiresSignIn('share', null)).toBe(false);
  });
});
