import * as SecureStore from 'expo-secure-store';

/**
 * The address a Change email is waiting on, kept on the phone: the server never returns an
 * email, and the old address stays in use until the new one's code is typed. One per account
 * (`owner` is the user's id), removed once it is confirmed and when that account signs out.
 */
const keyFor = (owner: string) => `pending.email.${owner}`;

// The screens that show it re-read it whenever it changes.
const listeners = new Set<() => void>();
export function onPendingEmailChange(listener: () => void): () => void {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}
const changed = () => listeners.forEach((listener) => listener());

export async function loadPendingEmail(owner: string): Promise<string | null> {
  try {
    return (await SecureStore.getItemAsync(keyFor(owner))) || null;
  } catch {
    return null;
  }
}

export async function savePendingEmail(owner: string, email: string): Promise<void> {
  try {
    await SecureStore.setItemAsync(keyFor(owner), email);
  } catch {
    // The row only loses its reminder.
  }
  changed();
}

export async function clearPendingEmail(owner: string): Promise<void> {
  try {
    await SecureStore.deleteItemAsync(keyFor(owner));
  } catch {
    // Nothing to clear.
  }
  changed();
}
