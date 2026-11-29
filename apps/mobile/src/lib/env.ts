/** Prism mock server (see apps/mobile/README.md). */
export const DEFAULT_API_URL = 'http://127.0.0.1:4010';
/** Origin the contract's examples use for mock media (contracts/mock-media). */
export const MOCK_MEDIA_ORIGIN = 'http://127.0.0.1:4011';

export interface AppEnv {
  apiUrl?: string;
  mockHost?: string;
}

/**
 * `EXPO_PUBLIC_API_URL` wins; otherwise `EXPO_PUBLIC_MOCK_HOST` (the dev machine's
 * LAN address, for a physical phone) points at its Prism; otherwise local Prism.
 */
export function resolveApiUrl({ apiUrl, mockHost }: AppEnv): string {
  const url =
    apiUrl?.trim() || (mockHost?.trim() ? `http://${mockHost.trim()}:4010` : DEFAULT_API_URL);
  return url.replace(/\/+$/, '');
}

/** Points the mock's `127.0.0.1:4011` media URLs at `mockHost`, so a phone can load them. */
export function rewriteMockMedia(json: string, mockHost: string | null | undefined): string {
  const host = mockHost?.trim();
  return host ? json.split(MOCK_MEDIA_ORIGIN).join(`http://${host}:4011`) : json;
}

// Static dot access so Expo inlines them (https://docs.expo.dev/guides/environment-variables/).
const env: AppEnv = {
  apiUrl: process.env.EXPO_PUBLIC_API_URL,
  mockHost: process.env.EXPO_PUBLIC_MOCK_HOST,
};

/** Base URL of the Platform API. */
export const API_URL: string = resolveApiUrl(env);
/** LAN host of the mock servers, or null when running against localhost or a real API. */
export const MOCK_HOST: string | null = env.mockHost?.trim() || null;
