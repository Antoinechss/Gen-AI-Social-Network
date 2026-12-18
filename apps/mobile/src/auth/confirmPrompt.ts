/**
 * What a new account that has not typed its code is refused: comment, nudge and spawn
 * (`403 email_not_confirmed`). The call names itself in its URL, so the sheet can say which.
 */
export type ConfirmAction = 'comment' | 'nudge' | 'spawn' | 'other';

export function confirmActionOf(url: string): ConfirmAction {
  const path = new URL(url, 'https://x.invalid').pathname;
  if (/\/nudges$/.test(path)) return 'nudge';
  if (/^\/v\d+\/spawn(\/|$)|^\/spawn(\/|$)/.test(path)) return 'spawn';
  if (/\/(comments|replies)(\/|$)/.test(path)) return 'comment';
  return 'other';
}

export function confirmTitle(action: ConfirmAction): string {
  switch (action) {
    case 'comment':
      return 'Confirm your email to comment';
    case 'nudge':
      return 'Confirm your email to nudge';
    case 'spawn':
      return 'Confirm your email to spawn a genial';
    default:
      return 'Confirm your email';
  }
}
