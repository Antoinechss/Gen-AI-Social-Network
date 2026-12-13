/**
 * What the app needs from the phone's push service, kept apart from the library that talks to
 * it (expo-notifications, `expoProvider.ts`) so that registering a token can be tested with a
 * fake. Until a provider is set (`setPushProvider`, by `usePushRegistration`), there is none:
 * nothing asks for permission and no token is sent.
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
