/** What the spawn form collects, and the rules it is checked against. */
export interface SpawnDraft {
  name: string;
  look: string;
  traits: string[];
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
  textMax: 400,
  voiceMax: 80,
  traits: 3,
  traitMax: 30,
} as const;

export const EMPTY_DRAFT: SpawnDraft = {
  name: '',
  look: '',
  traits: ['', '', ''],
  voice: '',
  story: '',
  city: null,
  showCredit: true,
  confirmed: false,
};

export const CONFIRMATION =
  'This is an original adult character, not a real person or an existing character';

/** The first thing missing from the draft, or null when it can be sent. */
export function firstProblem(draft: SpawnDraft): string | null {
  const name = draft.name.trim().length;
  if (name < LIMITS.nameMin || name > LIMITS.nameMax) {
    return `Name: ${LIMITS.nameMin} to ${LIMITS.nameMax} characters`;
  }
  if (draft.look.trim() === '') return 'Describe the look';
  if (draft.look.length > LIMITS.textMax) return `Look: up to ${LIMITS.textMax} characters`;
  if (draft.traits.length !== LIMITS.traits || draft.traits.some((t) => t.trim() === '')) {
    return `Write ${LIMITS.traits} personality traits`;
  }
  if (draft.traits.some((t) => t.length > LIMITS.traitMax)) {
    return `Traits: up to ${LIMITS.traitMax} characters each`;
  }
  if (draft.voice.trim() === '') return 'Write a voice';
  if (draft.voice.length > LIMITS.voiceMax) return `Voice: up to ${LIMITS.voiceMax} characters`;
  if (draft.story.trim() === '') return 'Write how the story starts';
  if (draft.story.length > LIMITS.textMax) return `Story: up to ${LIMITS.textMax} characters`;
  if (!draft.city) return 'Choose a home city';
  if (!draft.confirmed) return 'Confirm the character is original';
  return null;
}
