/**
 * "Express your vision": a spoken description that fills the spawn form. The fields stay the
 * source of truth: what the voice fills is marked until the person keeps or changes it, and
 * the form can't be sent before that.
 */
import { API_TARGET, type ApiTarget } from '@/lib/env';

import { searchCities } from './cities';
import { LIMITS, type GenderChoice, type SpawnDraft } from './draft';

export const MAX_RECORDING_MS = 30_000;
/** Shorter than this is a slip of the finger, not a description. */
export const MIN_RECORDING_MS = 2_000;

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

/**
 * What was heard: only what was said. A stand-in until the contract has the endpoint, whose
 * generated type replaces this one.
 */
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

/**
 * Only against the mock: there is no endpoint yet, and a build that talks to the real server
 * must not fill a tester's form with made-up values.
 */
export function visionAvailable(target: ApiTarget = API_TARGET): boolean {
  return target === 'prism';
}

/**
 * The draft with what was heard filled in and marked. `previous` holds what each newly marked
 * field had before, so it can be put back.
 */
export function applyVision(draft: SpawnDraft, heard: VisionResult) {
  const text = (value: string | undefined, max: number) => value?.trim().slice(0, max);
  // A city the form's own search doesn't know by that name is left out: the server would
  // refuse it, and the person picks one themselves.
  const city = heard.city && searchCities(heard.city).includes(heard.city) ? heard.city : undefined;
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
