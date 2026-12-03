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
