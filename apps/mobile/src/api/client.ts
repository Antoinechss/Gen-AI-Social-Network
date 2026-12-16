import createClient from 'openapi-fetch';

import type { paths } from './schema';
import { READ_TIMEOUT_MS, withTimeout } from './timeout';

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
  /** Rewrites JSON response bodies before parsing (e.g. mock media URLs for a phone). */
  transformJson?: (json: string) => string;
  /**
   * How long a read (`GET`) waits for an answer before it fails with a `RequestTimeout`, so no
   * screen waits for ever on a connection that goes quiet. Reads whose caller passes its own
   * `signal` (the spawn and plans calls have their own limit) are left to that caller. Writes are
   * never timed out here: a request that writes may well have gone through.
   */
  readTimeoutMs?: number;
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
  transformJson,
  readTimeoutMs = READ_TIMEOUT_MS,
}: ApiClientOptions): ApiClient {
  const fetchAndTransform = async (request: Request): Promise<Response> => {
    const response = await baseFetch(request);
    if (!transformJson || !response.headers.get('Content-Type')?.includes('json')) return response;
    const body = transformJson(await response.text());
    const headers = new Headers(response.headers);
    headers.delete('Content-Length');
    return new Response(body, {
      status: response.status,
      statusText: response.statusText,
      headers,
    });
  };

  const fetchWithAuth = async (request: Request): Promise<Response> => {
    if (!auth || request.headers.has('Authorization')) return fetchAndTransform(request);

    const token = auth.getAccessToken();
    const retry = request.clone();
    if (token) request.headers.set('Authorization', `Bearer ${token}`);
    const response = await fetchAndTransform(request);
    if (response.status !== 401 || !token) return response;

    const fresh = await auth.refreshAccessToken();
    if (!fresh || fresh === token) return response;
    retry.headers.set('Authorization', `Bearer ${fresh}`);
    return fetchAndTransform(retry);
  };

  const client = createClient<paths>({ baseUrl, fetch: fetchWithAuth });
  const read = client.GET;
  const GET = ((path: never, init?: { signal?: AbortSignal }) =>
    init?.signal
      ? read(path, init as never)
      : withTimeout(readTimeoutMs, (signal) =>
          read(path, { ...init, signal } as never),
        )) as unknown as typeof client.GET;
  return { ...client, GET };
}
