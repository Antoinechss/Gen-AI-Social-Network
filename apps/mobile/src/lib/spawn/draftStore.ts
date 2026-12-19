import * as SecureStore from 'expo-secure-store';

import { EMPTY_DRAFT, GENDERS, type SpawnDraft } from './draft';
import { VISION_FIELDS } from './vision';

/**
 * The form draft, kept on the phone so closing the app doesn't lose it. One key per field:
 * the store holds about 2 KB per key, and a 400-character paragraph can reach 1.6 KB.
 * The confirmation is never kept: it is given again for each spawn.
 */
const PREFIX = 'spawn.draft.v1.';
const TEXT_FIELDS = [
  'name',
  'age',
  'gender',
  'look',
  'personality',
  'voice',
  'story',
  'city',
] as const;
const KEYS = [...TEXT_FIELDS, 'showCredit', 'unreviewed'] as const;
/** Kept by earlier versions of the form (three traits; a gender in the person's own words);
 * only ever cleared. A saved gender other than woman or man loads as not chosen. */
const LEGACY_KEYS = ['traits', 'genderText'] as const;

export async function saveDraft(draft: SpawnDraft): Promise<void> {
  await Promise.all([
    ...TEXT_FIELDS.map((field) => SecureStore.setItemAsync(PREFIX + field, draft[field] ?? '')),
    SecureStore.setItemAsync(PREFIX + 'showCredit', draft.showCredit ? 'yes' : 'no'),
    SecureStore.setItemAsync(PREFIX + 'unreviewed', (draft.unreviewed ?? []).join(',')),
  ]);
}

/** The saved draft, or an empty one. Anything unreadable counts as not saved. */
export async function loadDraft(): Promise<SpawnDraft> {
  try {
    const [name, age, gender, look, personality, voice, story, city, credit, marked] =
      await Promise.all(KEYS.map((key) => SecureStore.getItemAsync(PREFIX + key)));
    const unreviewed = VISION_FIELDS.filter((field) => marked?.split(',').includes(field));
    return {
      name: name ?? '',
      age: age ?? '',
      gender: GENDERS.find((g) => g === gender) ?? '',
      look: look ?? '',
      personality: personality ?? '',
      voice: voice ?? '',
      story: story ?? '',
      city: city || null,
      showCredit: credit !== 'no',
      confirmed: false,
      ...(unreviewed.length > 0 ? { unreviewed } : {}),
    };
  } catch {
    return EMPTY_DRAFT;
  }
}

export async function clearDraft(): Promise<void> {
  await Promise.all(
    [...KEYS, ...LEGACY_KEYS].map((key) => SecureStore.deleteItemAsync(PREFIX + key)),
  );
}
