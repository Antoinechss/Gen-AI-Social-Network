import type { Problem } from './types';

function isProblem(value: unknown): value is Problem {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as Problem).code === 'string' &&
    typeof (value as Problem).status === 'number'
  );
}

/** A non-2xx response, carrying the RFC 9457 problem body when there is one. */
export class ApiError extends Error {
  readonly status: number;
  readonly problem: Problem | null;
  /** Seconds the server asks to wait (`Retry-After` on a `429`), when it said. */
  readonly retryAfter: number | null;

  constructor(status: number, problem: Problem | null, retryAfter: number | null = null) {
    super(problem?.detail ?? problem?.title ?? `Request failed with status ${status}`);
    this.name = 'ApiError';
    this.status = status;
    this.problem = problem;
    this.retryAfter = retryAfter;
  }

  get code(): string | undefined {
    return this.problem?.code;
  }

  static from(response: Response, body: unknown): ApiError {
    const wait = Number(response.headers.get('Retry-After'));
    return new ApiError(
      response.status,
      isProblem(body) ? body : null,
      Number.isFinite(wait) && wait > 0 ? Math.ceil(wait) : null,
    );
  }
}

/** An anonymous token was used on a user-only operation (`403 sign_in_required`). */
export function isSignInRequired(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403 && error.code === 'sign_in_required';
}

/** A new account that has not typed its code tried to comment, nudge or spawn. */
export function isEmailNotConfirmed(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403 && error.code === 'email_not_confirmed';
}

/** A moderator's sanction refused the request (`403 muted` or `account_banned`). */
export function isRestricted(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    error.status === 403 &&
    (error.code === 'muted' || error.code === 'account_banned')
  );
}

/** Message suitable for an alert; field errors (422) are listed one per line. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    const fields = error.problem?.errors?.map((e) => e.message) ?? [];
    return [error.message, ...fields].join('\n');
  }
  return error instanceof Error ? error.message : 'Something went wrong.';
}

/** A request that got no answer in time (see `withTimeout`). */
export class RequestTimeout extends Error {
  constructor() {
    super(TIMEOUT_MESSAGE);
    this.name = 'RequestTimeout';
  }
}

export const TIMEOUT_MESSAGE = 'This is taking too long. Check your connection and try again.';
export const OFFLINE_MESSAGE = 'Signal lost. Check your connection and try again.';
export const SERVER_ERROR_MESSAGE = 'Something went wrong on our side. Try again in a moment.';

/**
 * What an error screen says. No HTTP response at all means the connection; a 5xx or
 * an unreadable body means our server; a refused request keeps the server's reason.
 */
export function describeError(error: unknown): { icon: 'antenna' | 'glitch'; message: string } {
  if (error instanceof ApiError) {
    return {
      icon: 'glitch',
      message: error.status >= 500 ? SERVER_ERROR_MESSAGE : errorMessage(error),
    };
  }
  if (error instanceof SyntaxError) return { icon: 'glitch', message: SERVER_ERROR_MESSAGE };
  if (error instanceof RequestTimeout) return { icon: 'antenna', message: TIMEOUT_MESSAGE };
  return { icon: 'antenna', message: OFFLINE_MESSAGE };
}

type FetchResult<T> = { data?: T; error?: unknown; response: Response };

/** Turns an openapi-fetch result into data, or throws an ApiError (for TanStack Query). */
export async function unwrap<T>(request: Promise<FetchResult<T>>): Promise<T> {
  const { data, error, response } = await request;
  if (!response.ok) {
    const failure = ApiError.from(response, error);
    // Whoever made the call, the reader is told to confirm their email (see `ConfirmPromptHost`).
    if (isEmailNotConfirmed(failure)) emailNotConfirmed?.(response.url);
    throw failure;
  }
  return data as T;
}

let emailNotConfirmed: ((url: string) => void) | null = null;

/** The app's one answer to `email_not_confirmed`, whichever call it came from. */
export function onEmailNotConfirmed(listener: ((url: string) => void) | null): void {
  emailNotConfirmed = listener;
}
