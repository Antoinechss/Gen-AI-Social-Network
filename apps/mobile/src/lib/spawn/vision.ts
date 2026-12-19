/**
 * "Express your vision": a spoken description that fills the spawn form. The fields stay the
 * source of truth: what the voice fills is marked until the person keeps or changes it, and
 * the form can't be sent before that.
 */
import { ApiError } from '@/api/errors';
import type { components } from '@/api/schema';
import { API_TARGET, type ApiTarget } from '@/lib/env';

import { fold, searchCities } from './cities';
import { LIMITS, type GenderChoice, type SpawnDraft } from './draft';
import { refusalOf } from './problems';

export const MAX_RECORDING_MS = 30_000;
/** The server refuses anything shorter. */
export const MIN_RECORDING_MS = 10_000;

/** The fields a description can fill, in the form's order. Never the confirmation. */
export const VISION_FIELDS = [
  'name',
  'age',
  'gender',
  'look',
  'personality',
  'voice',
  'story',
  'city',
] as const;
export type VisionField = (typeof VISION_FIELDS)[number];

/** What was heard, in the form's own names: only what was said. */
export interface VisionResult {
  name?: string;
  age?: number;
  gender?: GenderChoice;
  look?: string;
  personality?: string;
  voice?: string;
  story?: string;
  city?: string;
}

/** The server's suggestions as `VisionResult`: a `null` is a field that wasn't said. */
export function visionResultOf(
  suggestions: components['schemas']['SpawnSuggestions'],
): VisionResult {
  return {
    name: suggestions.name ?? undefined,
    age: suggestions.age ?? undefined,
    gender: suggestions.gender ?? undefined,
    look: suggestions.look ?? undefined,
    personality: suggestions.personality ?? undefined,
    voice: suggestions.voice ?? undefined,
    story: suggestions.story ?? undefined,
    city: suggestions.home_city ?? undefined,
  };
}

/**
 * Only against the mock for now. A server with the feature off answers `503`, and the app has
 * no way to ask beforehand (`GET /config` doesn't say), so a build on the real server hides
 * the button until it can.
 */
export function visionAvailable(target: ApiTarget = API_TARGET): boolean {
  return target === 'prism';
}

/**
 * The city of the form's list for what was said ("Tokyo, Japan", or just "Tokyo": then the
 * largest of that name), if there is one. The server takes no other.
 */
function cityOf(said: string | undefined): string | undefined {
  if (!said) return undefined;
  const typed = fold(said);
  return searchCities(said).find(
    (label) => fold(label) === typed || fold(label.split(',')[0]!) === typed,
  );
}

/**
 * The draft with what was heard filled in and marked. `previous` holds what each newly marked
 * field had before, so it can be put back.
 */
export function applyVision(draft: SpawnDraft, heard: VisionResult) {
  const text = (value: string | undefined, max: number) => value?.trim().slice(0, max);
  // A city the form's list doesn't have is left out, and the person picks one themselves.
  const city = cityOf(heard.city);
  const values: Partial<SpawnDraft> = {
    name: text(heard.name, LIMITS.nameMax),
    age: heard.age === undefined ? undefined : String(Math.trunc(heard.age)),
    gender: heard.gender,
    look: text(heard.look, LIMITS.textMax),
    personality: text(heard.personality, LIMITS.personalityMax),
    voice: text(heard.voice, LIMITS.voiceMax),
    story: text(heard.story, LIMITS.textMax),
    city,
  };
  const next: SpawnDraft = { ...draft };
  const previous: Partial<SpawnDraft> = {};
  const marked = new Set<VisionField>(draft.unreviewed);
  let filled = 0;
  for (const field of VISION_FIELDS) {
    const value = values[field];
    if (!value || value === draft[field]) continue;
    // A field still marked from an earlier recording keeps what was there before that one.
    if (!marked.has(field)) Object.assign(previous, { [field]: draft[field] });
    Object.assign(next, { [field]: value });
    marked.add(field);
    filled += 1;
  }
  next.unreviewed = VISION_FIELDS.filter((field) => marked.has(field));
  return { draft: next, previous, filled };
}

/** What the person is told when a voice note is refused or lost. */
export interface VisionRefusal {
  message: string;
  /** This recording is no use any more: back to the button. Otherwise it can be sent again. */
  drop: boolean;
  /** Not a spawner, or no genial left: the screen changes, as when the form is sent. */
  notSpawner?: boolean;
}

export function visionRefusalOf(error: unknown): VisionRefusal {
  const again = { message: 'That didn’t go through. Try again.', drop: false };
  if (!(error instanceof ApiError)) return again;
  switch (error.code) {
    case 'spawner_code_required':
    case 'spawn_limit_reached':
      return { message: refusalOf(error).message, drop: true, notSpawner: true };
    case 'sign_in_required':
    case 'muted':
    case 'account_banned':
      return { message: '', drop: false };
    case 'email_not_confirmed':
      return { message: 'Confirm your email, then try again.', drop: false };
    case 'audio_too_large':
    case 'unsupported_media_type':
      return { message: 'That didn’t work. Try again.', drop: false };
    case 'audio_invalid':
      return { message: 'Record between 10 and 30 seconds.', drop: true };
    case 'audio_no_speech':
      return { message: 'We couldn’t hear any words. Try somewhere quieter.', drop: true };
    case 'rate_limited':
      return {
        message: 'That’s today’s voice notes used. Fill in the form, or try tomorrow.',
        drop: true,
      };
    case 'vision_unavailable':
    case 'spawns_paused':
      return {
        message: 'We can’t listen right now. Fill in the form, or try later.',
        drop: false,
      };
    default:
      return again;
  }
}

/** Said near the button when the day's voice notes run low. */
export function usesLeftText(left: number): string | null {
  if (left > 2) return null;
  if (left <= 0) return 'No voice notes left today.';
  return left === 1 ? '1 voice note left today.' : `${left} voice notes left today.`;
}

/** "0:07" */
export function clock(ms: number): string {
  const seconds = Math.floor(ms / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

/** A meter reading (dB below full scale) as a bar's height, from 0 to 1. */
export function levelOf(decibels: number | undefined): number {
  if (decibels === undefined || !Number.isFinite(decibels)) return 0;
  return Math.min(1, Math.max(0, (decibels + 60) / 60));
}
