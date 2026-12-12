/**
 * Stand-ins for the spawn backend, which doesn't exist yet. Every call resolves after a
 * short wait, like a request would. Replace with the real hooks when the contract lands.
 */
import type { SpawnDraft } from './draft';

export const MAX_TRIES = 3;
export const CREATE_DELAY_MS = 2500;
export const RETRY_DELAY_MS = 1200;

export const CITIES = [
  'Lisbon, Portugal',
  'Paris, France',
  'Berlin, Germany',
  'Madrid, Spain',
  'Rome, Italy',
  'Amsterdam, Netherlands',
  'London, United Kingdom',
  'Reykjavik, Iceland',
  'Istanbul, Türkiye',
  'Cairo, Egypt',
  'Lagos, Nigeria',
  'Nairobi, Kenya',
  'Cape Town, South Africa',
  'Mumbai, India',
  'Bangkok, Thailand',
  'Singapore, Singapore',
  'Seoul, South Korea',
  'Tokyo, Japan',
  'Osaka, Japan',
  'Sydney, Australia',
  'Auckland, New Zealand',
  'Vancouver, Canada',
  'New York, United States',
  'Los Angeles, United States',
  'Mexico City, Mexico',
  'Bogotá, Colombia',
  'São Paulo, Brazil',
  'Buenos Aires, Argentina',
] as const;

/** Cities matching what was typed (anywhere in the name), at most `limit`. */
export function searchCities(query: string, limit = 6): string[] {
  const q = query.trim().toLowerCase();
  if (q === '') return [];
  return CITIES.filter((city) => city.toLowerCase().includes(q)).slice(0, limit);
}

export interface LookCandidate {
  id: string;
  /** What the placeholder shows until real images exist. */
  label: string;
}

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/** Three candidate looks for the draft. `attempt` starts at 1. */
export async function generateLooks(
  _draft: SpawnDraft,
  attempt: number,
  delayMs: number,
): Promise<LookCandidate[]> {
  await wait(delayMs);
  return ['A', 'B', 'C'].map((letter) => ({
    id: `look-${attempt}-${letter}`,
    label: `Look ${attempt}${letter}`,
  }));
}
