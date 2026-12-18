import { ApiError, errorMessage } from '@/api/errors';

/** Said for a code that is wrong, expired or used: the server says them all the same way. */
export const CODE_DIDNT_WORK = 'That code didn’t work. Check it, or ask for a new one.';
export const TOO_MANY_TRIES = 'Too many tries. Ask for a new code.';
export const WRONG_PASSWORD = 'That password isn’t right.';

export const tryAgainIn = (seconds: number): string =>
  `Try again in ${seconds} ${seconds === 1 ? 'second' : 'seconds'}`;

/**
 * What a failed account call says, in the words of the brief: never whether an address has
 * an account, and the server's own message only for what it explains well (a `422` on a field).
 */
export function accountErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'invalid_code') return CODE_DIDNT_WORK;
    if (error.code === 'too_many_attempts') return TOO_MANY_TRIES;
    if (error.code === 'wrong_password') return WRONG_PASSWORD;
    if (error.status === 429) return tryAgainIn(error.retryAfter ?? 60);
  }
  return errorMessage(error);
}
