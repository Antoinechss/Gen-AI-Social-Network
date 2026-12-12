import * as SecureStore from 'expo-secure-store';

/** Bump it to show the welcome again, for instance when what it promises changes. */
const SEEN = 'onboarding.seen.v1';

export async function hasSeenWelcome(): Promise<boolean> {
  try {
    return (await SecureStore.getItemAsync(SEEN)) !== null;
  } catch {
    return false; // better shown twice than never
  }
}

export async function markWelcomeSeen(): Promise<void> {
  await SecureStore.setItemAsync(SEEN, 'yes');
}

/** What the person picked on the start screen. Kept on the phone only. */
export type StartChoice = 'spawn' | 'watch';

const CHOICE = 'onboarding.choice.v1';

export async function getStartChoice(): Promise<StartChoice | null> {
  try {
    const value = await SecureStore.getItemAsync(CHOICE);
    return value === 'spawn' || value === 'watch' ? value : null;
  } catch {
    return null;
  }
}

export async function setStartChoice(choice: StartChoice): Promise<void> {
  await SecureStore.setItemAsync(CHOICE, choice);
}

/** Development only: forgets the choice and the AI notice, so the first launch can be seen again. */
export async function resetOnboarding(): Promise<void> {
  await SecureStore.deleteItemAsync(SEEN);
  await SecureStore.deleteItemAsync(CHOICE);
}
