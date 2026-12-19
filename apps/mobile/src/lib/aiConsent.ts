import * as SecureStore from 'expo-secure-store';

/**
 * The person's agreement that AI providers read what they write or say (comment, nudge, spawn,
 * voice note). Asked once per account, before the first of those, and kept on this phone with
 * its date: the API has nowhere to store it yet.
 */
export const AI_CONSENT_TEXT =
  'Genials uses AI providers (Anthropic, fal) to turn what you write or say into your genials’ content.';

/** Raise it when the text above or who receives the words changes: everyone is asked again. */
export const AI_CONSENT_VERSION = 1;

const keyFor = (owner: string) => `ai.consent.${owner}`;

export function hasAiConsent(owner: string): boolean {
  try {
    const kept = SecureStore.getItem(keyFor(owner));
    if (!kept) return false;
    return (JSON.parse(kept) as { version?: number }).version === AI_CONSENT_VERSION;
  } catch {
    return false;
  }
}

/** The action the sheet is asking about: one at a time, gone once the sheet is. */
let held: { owner: string; run: () => void } | null = null;

/** Keeps `run` until the person answers; false if the sheet is already asking. */
export function holdForConsent(owner: string, run: () => void): boolean {
  if (held) return false;
  held = { owner, run };
  return true;
}

/** "Agree": records it with its date, and hands back the action that was waiting. */
export function agreeAiConsent(): (() => void) | null {
  if (!held) return null;
  const { owner, run } = held;
  held = null;
  try {
    SecureStore.setItem(
      keyFor(owner),
      JSON.stringify({ version: AI_CONSENT_VERSION, agreed_at: new Date().toISOString() }),
    );
  } catch {
    // Not kept: they are asked again next time. What they agreed to now still goes ahead.
  }
  return run;
}

/** "Not now", or the sheet swiped away: the waiting action is dropped. */
export function dropHeld(): void {
  held = null;
}
