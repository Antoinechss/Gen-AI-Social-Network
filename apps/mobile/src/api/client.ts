import createClient from 'openapi-fetch';

import type { paths } from './schema';

/** How the client gets and renews the bearer token. */
export interface AuthBridge {
  getAccessToken: () => string | null;
  /** Renews the session; resolves to the new access token, or null if it could not. */
  refreshAccessToken: () => Promise<string | null>;
}

export interface ApiClientOptions {
  baseUrl: string;
  /** Omit for the auth endpoints, which send their own (or no) Authorization header. */
  auth?: AuthBridge;
  fetch?: (request: Request) => Promise<Response>;
}

export type ApiClient = ReturnType<typeof createClient<paths>>;

/**
 * Typed Platform API client (openapi-fetch over the generated `paths`).
 * With `auth`, every request carries `Authorization: Bearer <access token>` and a
 * `401` is retried once after refreshing the session.
 */
export function createApiClient({
  baseUrl,
  auth,
  fetch: baseFetch = (request) => globalThis.fetch(request),
}: ApiClientOptions): ApiClient {
  const fetchWithAuth = async (request: Request): Promise<Response> => {
    if (!auth || request.headers.has('Authorization')) return baseFetch(request);

    const token = auth.getAccessToken();
    const retry = request.clone();
    if (token) request.headers.set('Authorization', `Bearer ${token}`);
    const response = await baseFetch(request);
    if (response.status !== 401 || !token) return response;

    const fresh = await auth.refreshAccessToken();
    if (!fresh || fresh === token) return response;
    retry.headers.set('Authorization', `Bearer ${fresh}`);
    return baseFetch(retry);
  };

  return createClient<paths>({ baseUrl, fetch: fetchWithAuth });
}
