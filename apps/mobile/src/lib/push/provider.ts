/**
 * What the app needs from the phone's push service, kept apart from the library that talks to
 * it (expo-notifications) so that registering a token can be tested and so that the app builds
 * without it. Until an adapter is set (`setPushProvider`), there is no provider: nothing asks
 * for permission and no token is sent. The adapter is the one file to add once the package is.
 */
export type PushPermission = 'granted' | 'denied' | 'undetermined';

export interface PushProvider {
  platform: 'ios' | 'android';
  /** The permission as it stands, without asking. */
  permission(): Promise<PushPermission>;
  /** Asks the person. */
  ask(): Promise<PushPermission>;
  /** The Expo push token, or null when there is none (a simulator, no project). */
  token(): Promise<string | null>;
}

let provider: PushProvider | null = null;

export function setPushProvider(next: PushProvider | null): void {
  provider = next;
}

export function getPushProvider(): PushProvider | null {
  return provider;
}
