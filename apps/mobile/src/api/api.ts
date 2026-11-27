import { refreshAccessToken } from '@/auth/session';
import { useAuthStore } from '@/auth/store';
import { API_URL } from '@/lib/env';

import { createApiClient } from './client';

/** The app's Platform API client, authenticated with the current session. */
export const api = createApiClient({
  baseUrl: API_URL,
  auth: {
    getAccessToken: () => useAuthStore.getState().session?.accessToken ?? null,
    refreshAccessToken,
  },
});
