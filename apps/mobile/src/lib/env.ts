/** Prism mock server (see apps/mobile/README.md). */
export const DEFAULT_API_URL = 'http://127.0.0.1:4010';

/**
 * Base URL of the Platform API. Read with static dot access so Expo inlines it
 * (https://docs.expo.dev/guides/environment-variables/).
 */
export const API_URL: string = (process.env.EXPO_PUBLIC_API_URL || DEFAULT_API_URL).replace(
  /\/+$/,
  '',
);
