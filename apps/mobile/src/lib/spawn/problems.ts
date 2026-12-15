import { ApiError, describeError } from '@/api/errors';

/** What the person is told when a spawn call is refused, and what the screen does next. */
export interface SpawnRefusal {
  message: string;
  /** `active_spawn`: the spawn already in progress, to carry on with. */
  activeSpawnId?: string;
  /** `spawner_code_required`: the person isn't a spawner yet (ask for the tester code). */
  needsCode?: boolean;
  /** `spawn_limit_reached`: the one genial is already used. */
  limitReached?: boolean;
  /** Spawning is off for a moment: nothing to fix on the form. */
  paused?: boolean;
  /** Worth sending again with the same key (a connection or server failure). */
  retryable: boolean;
}

/** Turns a refused `POST /spawn/genials` (or a pick, or new looks) into words. */
export function refusalOf(error: unknown): SpawnRefusal {
  if (!(error instanceof ApiError)) {
    return { message: describeError(error).message, retryable: true };
  }
  switch (error.code) {
    case 'spawner_code_required':
      return {
        message: 'Spawning is invite-only during the alpha. Enter your tester code to unlock it.',
        needsCode: true,
        retryable: false,
      };
    case 'spawn_limit_reached':
      return {
        message: 'You have already spawned your genial.',
        limitReached: true,
        retryable: false,
      };
    case 'active_spawn':
      return {
        message: 'You already have a genial in progress.',
        activeSpawnId: error.problem?.detail ?? undefined,
        retryable: false,
      };
    case 'spawns_paused':
      return {
        message: 'New genials are paused for a moment. Try again soon.',
        paused: true,
        retryable: true,
      };
    case 'moderation_unavailable':
      return {
        message: 'We can’t check the form right now. Try again in a moment.',
        retryable: true,
      };
    case 'spawn_blocked':
      return {
        message: error.problem?.detail ?? 'This genial can’t be made.',
        retryable: false,
      };
    case 'rate_limited':
      return {
        message: 'You’ve sent the most forms for today. Try again tomorrow.',
        retryable: false,
      };
    case 'validation_failed':
      return { message: describeError(error).message, retryable: false };
    case 'no_tries_left':
      return { message: 'No tries left. Pick one of these.', retryable: false };
    case 'spawn_expired':
      return { message: 'This spawn expired. Start again.', retryable: false };
    default:
      return { message: describeError(error).message, retryable: error.status >= 500 };
  }
}

/** What the person is told when a tester code is refused, under the code field. */
export function codeRefusalOf(error: unknown): string {
  if (error instanceof ApiError) {
    switch (error.code) {
      case 'spawner_code_invalid':
        return 'This code doesn’t work. Check it and try again.';
      case 'spawner_code_revoked':
        return 'This code was withdrawn. Ask for another one.';
      case 'spawner_code_used':
        return 'This code was already used. Ask for another one.';
      case 'already_spawner':
        return 'You can already spawn a genial. Keep this code for someone else.';
      case 'rate_limited':
        return 'Too many wrong codes. Try again in a while.';
    }
  }
  return describeError(error).message;
}

/** Why a spawn failed, in words (the contract gives codes; the app writes the text). */
export const FAILURE_TEXT: Record<string, string> = {
  looks_failed: 'We couldn’t draw looks that fit. Change the description a little and try again.',
  provider_error: 'A service we use failed. Nothing was kept. Try again in a little while.',
  timed_out: 'It took too long. Try again.',
  busy: 'We’re making a lot of genials today. Try again later.',
  cancelled: 'This spawn was cancelled.',
};

/** What each `step` says while a genial is being made. */
export const STEP_TEXT: Record<string, string> = {
  queued: 'Waiting for a free spot…',
  writing_profile: 'Writing the character…',
  drawing_looks: 'Drawing the looks…',
  making_voices: 'Recording the voices…',
  drawing_angles: 'Drawing the other angles…',
  setting_up: 'Setting everything up…',
  paused: 'Spawning is paused for a moment. It will finish soon.',
};
