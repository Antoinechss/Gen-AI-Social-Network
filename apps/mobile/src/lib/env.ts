/** Where the app sends its API calls: the Prism mock, or a local services/api. */
export type ApiTarget = 'prism' | 'api';

const LOCALHOST = '127.0.0.1';
/** Origin the contract's examples use for mock media (contracts/mock-media). */
export const MOCK_MEDIA_ORIGIN = `http://${LOCALHOST}:4011`;

export interface AppEnv {
  apiTarget?: string;
  apiUrl?: string;
  mockHost?: string;
}

/** `EXPO_PUBLIC_API_TARGET`: `prism` (the default) or `api`. Throws on anything else. */
export function resolveApiTarget({ apiTarget }: AppEnv): ApiTarget {
  const target = apiTarget?.trim() || 'prism';
  if (target !== 'prism' && target !== 'api') {
    throw new Error(`EXPO_PUBLIC_API_TARGET must be "prism" or "api", not "${target}".`);
  }
  return target;
}

/**
 * `EXPO_PUBLIC_API_URL` wins. Otherwise the target's local server, on
 * `EXPO_PUBLIC_MOCK_HOST` (the dev machine's LAN address, for a physical phone) or
 * localhost. Prism serves the contract's paths at the root, services/api under `/v0`.
 */
export function resolveApiUrl(env: AppEnv): string {
  const host = env.mockHost?.trim() || LOCALHOST;
  const local = resolveApiTarget(env) === 'api' ? `http://${host}:8000/v0` : `http://${host}:4010`;
  return (env.apiUrl?.trim() || local).replace(/\/+$/, '');
}

/**
 * The host to use in mock media URLs, or null to leave URLs alone. Only Prism needs it:
 * services/api returns media URLs on the host the app called.
 */
export function resolveMockHost(env: AppEnv): string | null {
  return resolveApiTarget(env) === 'prism' ? env.mockHost?.trim() || null : null;
}

/** Points the mock's `127.0.0.1:4011` media URLs at `mockHost`, so a phone can load them. */
export function rewriteMockMedia(json: string, mockHost: string | null | undefined): string {
  const host = mockHost?.trim();
  return host ? json.split(MOCK_MEDIA_ORIGIN).join(`http://${host}:4011`) : json;
}

// Static dot access so Expo inlines them (https://docs.expo.dev/guides/environment-variables/).
const env: AppEnv = {
  apiTarget: process.env.EXPO_PUBLIC_API_TARGET,
  apiUrl: process.env.EXPO_PUBLIC_API_URL,
  mockHost: process.env.EXPO_PUBLIC_MOCK_HOST,
};

/** Which server the app talks to: the Prism mock, or services/api. */
export const API_TARGET: ApiTarget = resolveApiTarget(env);
/** Base URL of the Platform API. */
export const API_URL: string = resolveApiUrl(env);
/** LAN host of the mock servers, or null when running against localhost or services/api. */
export const MOCK_HOST: string | null = resolveMockHost(env);
/** Where people write to us, and the contact point under the EU Digital Services Act.
 * `EXPO_PUBLIC_CONTACT_EMAIL` replaces it. */
export const CONTACT_EMAIL: string =
  process.env.EXPO_PUBLIC_CONTACT_EMAIL?.trim() || 'contact@genialsocial.app';
