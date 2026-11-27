import { refreshAccessToken } from '@/auth/session';
import { useAuthStore } from '@/auth/store';
import { API_URL, MOCK_HOST, rewriteMockMedia } from '@/lib/env';

import { createApiClient } from './client';

/** The app's Platform API client, authenticated with the current session. */
export const api = createApiClient({
  baseUrl: API_URL,
  // Only when EXPO_PUBLIC_MOCK_HOST is set (physical phone against the mock).
  transformJson: MOCK_HOST ? (json) => rewriteMockMedia(json, MOCK_HOST) : undefined,
  auth: {
    getAccessToken: () => useAuthStore.getState().session?.accessToken ?? null,
    refreshAccessToken,
  },
});
