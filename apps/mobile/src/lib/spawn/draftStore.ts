import * as SecureStore from 'expo-secure-store';

import { EMPTY_DRAFT, LIMITS, type SpawnDraft } from './draft';

/**
 * The form draft, kept on the phone so closing the app doesn't lose it. One key per field:
 * the store holds about 2 KB per key, and a 400-character paragraph can reach 1.6 KB.
 * The confirmation is never kept: it is given again for each spawn.
 */
const PREFIX = 'spawn.draft.v1.';
const TEXT_FIELDS = ['name', 'look', 'voice', 'story', 'city'] as const;
const KEYS = [...TEXT_FIELDS, 'traits'] as const;

export async function saveDraft(draft: SpawnDraft): Promise<void> {
  await Promise.all([
    ...TEXT_FIELDS.map((field) => SecureStore.setItemAsync(PREFIX + field, draft[field] ?? '')),
    SecureStore.setItemAsync(PREFIX + 'traits', JSON.stringify(draft.traits)),
  ]);
}

/** The saved draft, or an empty one. Anything unreadable counts as not saved. */
export async function loadDraft(): Promise<SpawnDraft> {
  try {
    const [name, look, voice, story, city, traits] = await Promise.all(
      KEYS.map((key) => SecureStore.getItemAsync(PREFIX + key)),
    );
    const parsed: unknown = traits ? JSON.parse(traits) : null;
    const list =
      Array.isArray(parsed) && parsed.length === LIMITS.traits
        ? parsed.map((t) => (typeof t === 'string' ? t : ''))
        : EMPTY_DRAFT.traits;
    return {
      name: name ?? '',
      look: look ?? '',
      voice: voice ?? '',
      story: story ?? '',
      city: city || null,
      traits: list,
      confirmed: false,
    };
  } catch {
    return EMPTY_DRAFT;
  }
}

export async function clearDraft(): Promise<void> {
  await Promise.all(KEYS.map((key) => SecureStore.deleteItemAsync(PREFIX + key)));
}
