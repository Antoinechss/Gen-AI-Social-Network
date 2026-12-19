import * as SecureStore from 'expo-secure-store';

/**
 * The account's address as this phone last saw it typed (sign-up, log-in, a confirmed change),
 * for a server too old to send `Me.email`. One per account (`owner` is the user's id), removed when that
 * account signs out. A change made on another phone isn't seen here.
 */
const keyFor = (owner: string) => `known.email.${owner}`;

export async function loadKnownEmail(owner: string): Promise<string | null> {
  try {
    return (await SecureStore.getItemAsync(keyFor(owner))) || null;
  } catch {
    return null;
  }
}

export async function saveKnownEmail(owner: string, email: string): Promise<void> {
  try {
    await SecureStore.setItemAsync(keyFor(owner), email);
  } catch {
    // The screen only says less.
  }
}

export async function clearKnownEmail(owner: string): Promise<void> {
  try {
    await SecureStore.deleteItemAsync(keyFor(owner));
  } catch {
    // Nothing to clear.
  }
}
