/** What the spawn form collects, and the rules it is checked against. */
export const GENDERS = ['woman', 'man', 'non-binary', 'other'] as const;
export type GenderChoice = (typeof GENDERS)[number];

export interface SpawnDraft {
  name: string;
  /** What was typed; a number once valid. */
  age: string;
  /** One of the three, or `other` (then `genderText` holds their own words), or '' for none yet. */
  gender: GenderChoice | '';
  genderText: string;
  look: string;
  personality: string;
  voice: string;
  story: string;
  city: string | null;
  /** "Show my name on the genial": the spawn request's `show_credit`. */
  showCredit: boolean;
  confirmed: boolean;
}

export const LIMITS = {
  nameMin: 2,
  nameMax: 20,
  ageMin: 18,
  ageMax: 120,
  genderMax: 40,
  textMax: 400,
  voiceMax: 80,
  personalityMax: 400,
} as const;

export const EMPTY_DRAFT: SpawnDraft = {
  name: '',
  age: '',
  gender: '',
  genderText: '',
  look: '',
  personality: '',
  voice: '',
  story: '',
  city: null,
  showCredit: true,
  confirmed: false,
};

export const CONFIRMATION =
  'This is an original adult character, not a real person or an existing character';

/** The age as a whole number, or null if what was typed isn't one. */
export function ageOf(draft: Pick<SpawnDraft, 'age'>): number | null {
  const text = draft.age.trim();
  return /^\d{1,3}$/.test(text) ? Number(text) : null;
}

/** Why the age can't be sent, or null. Genials are adults: under 18 is refused. */
export function ageProblem(draft: Pick<SpawnDraft, 'age'>): string | null {
  if (draft.age.trim() === '') return 'Write an age';
  const age = ageOf(draft);
  if (age === null) return 'Age: a whole number';
  if (age < LIMITS.ageMin) return `Genials are adults: ${LIMITS.ageMin} or older`;
  if (age > LIMITS.ageMax) return `Age: ${LIMITS.ageMin} to ${LIMITS.ageMax}`;
  return null;
}

/** The gender as the contract wants it: woman, man, non-binary, or the person's own words. */
export function genderOf(draft: Pick<SpawnDraft, 'gender' | 'genderText'>): string {
  return draft.gender === 'other' ? draft.genderText.trim() : draft.gender;
}

/** The first thing missing from the draft, or null when it can be sent. */
export function firstProblem(draft: SpawnDraft): string | null {
  const name = draft.name.trim().length;
  if (name < LIMITS.nameMin || name > LIMITS.nameMax) {
    return `Name: ${LIMITS.nameMin} to ${LIMITS.nameMax} characters`;
  }
  const age = ageProblem(draft);
  if (age) return age;
  if (draft.gender === '') return 'Choose a gender';
  if (draft.gender === 'other' && draft.genderText.trim() === '') return 'Write a gender';
  if (genderOf(draft).length > LIMITS.genderMax) {
    return `Gender: up to ${LIMITS.genderMax} characters`;
  }
  if (draft.look.trim() === '') return 'Describe the look';
  if (draft.look.length > LIMITS.textMax) return `Look: up to ${LIMITS.textMax} characters`;
  if (draft.personality.trim() === '') return 'Describe the personality';
  if (draft.personality.length > LIMITS.personalityMax) {
    return `Personality: up to ${LIMITS.personalityMax} characters`;
  }
  if (draft.voice.trim() === '') return 'Write a voice';
  if (draft.voice.length > LIMITS.voiceMax) return `Voice: up to ${LIMITS.voiceMax} characters`;
  if (draft.story.trim() === '') return 'Write how the story starts';
  if (draft.story.length > LIMITS.textMax) return `Story: up to ${LIMITS.textMax} characters`;
  if (!draft.city) return 'Choose a home city';
  if (!draft.confirmed) return 'Confirm the character is original';
  return null;
}
