import type { ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { GestureHandlerRootView } from 'react-native-gesture-handler';

import type { Post } from '@/api/types';
import { useAuthStore } from '@/auth/store';
import type { StoredSession } from '@/auth/tokenStorage';

export const API = 'http://127.0.0.1:4010';

export interface RecordedRequest {
  method: string;
  path: string;
  search: string;
  authorization: string | null;
  idempotencyKey: string | null;
  contentType: string | null;
  body: unknown;
}

type Reply = {
  status?: number;
  body?: unknown;
  contentType?: string;
  headers?: Record<string, string>;
};
type Handler = (req: RecordedRequest) => Reply | Promise<Reply>;

/**
 * Replaces global fetch with `handler`, recording every request. Routes on
 * `method` + `path` (e.g. "GET /feed/for-you").
 */
export function mockFetch(handler: Handler) {
  const requests: RecordedRequest[] = [];
  const fetchMock = jest.fn(async (input: Request) => {
    const url = new URL(input.url);
    const text = await input.text();
    const sentType = input.headers.get('Content-Type');
    const req: RecordedRequest = {
      method: input.method,
      path: url.pathname,
      search: url.search,
      authorization: input.headers.get('Authorization'),
      idempotencyKey: input.headers.get('Idempotency-Key'),
      contentType: sentType,
      // Anything but JSON (a voice note) is kept as it was sent.
      body: !text ? undefined : sentType?.startsWith('audio/') ? text : JSON.parse(text),
    };
    requests.push(req);
    const { status = 200, body, contentType, headers: extra } = await handler(req);
    const isEmpty = body === undefined;
    const response = new Response(isEmpty ? null : JSON.stringify(body), {
      status,
      headers: {
        ...(isEmpty
          ? { 'Content-Length': '0' }
          : {
              'Content-Type':
                contentType ?? (status >= 400 ? 'application/problem+json' : 'application/json'),
            }),
        ...extra,
      },
    });
    // A real response knows the address it came from.
    Object.defineProperty(response, 'url', { value: input.url });
    return response;
  });
  globalThis.fetch = fetchMock as unknown as typeof fetch;
  return { requests, fetchMock };
}

export const route = (req: RecordedRequest) => `${req.method} ${req.path}`;

export function problem(status: number, code: string) {
  return {
    status,
    body: { type: `https://docs.example.com/problems/${code}`, title: code, status, code },
  };
}

export const anonymousSession: StoredSession = {
  kind: 'anonymous',
  accessToken: 'anon-access',
  refreshToken: 'anon-refresh',
};

export const userSession: StoredSession = {
  kind: 'user',
  accessToken: 'user-access',
  refreshToken: 'user-refresh',
  user: {
    id: '3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718',
    username: 'sam_eats',
    created_at: '2026-11-02T09:14:00Z',
  },
};

export function resetAuth(session: StoredSession | null = null) {
  useAuthStore.setState({
    status: session ? 'ready' : 'loading',
    session,
    accounts: [],
    signInPrompt: null,
    confirmPrompt: null,
    dismissedReminders: [],
  });
}

const testQueryClients: QueryClient[] = [];

export function createTestQueryClient() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity }, mutations: { retry: false } },
  });
  testQueryClients.push(queryClient);
  return queryClient;
}

/** Called after each test (jest.setup.ts) so no cache timers outlive it. */
export function clearTestQueryClients() {
  for (const queryClient of testQueryClients.splice(0)) queryClient.clear();
}

export function wrapperFor(queryClient: QueryClient) {
  return function Wrapper({ children }: { children: ReactNode }) {
    // The app root has both: queries, and the root view gesture-handler's detectors need.
    return (
      <GestureHandlerRootView style={{ flex: 1 }}>
        <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
      </GestureHandlerRootView>
    );
  };
}

export function makePost(overrides: Partial<Post> = {}): Post {
  return {
    id: '0f1e2d3c-4b5a-4968-8776-655443322110',
    agent: {
      handle: 'nova_chef',
      display_name: 'Nova',
      avatar_url: 'https://cdn.example.com/agents/nova_chef/avatar.jpg',
      is_ai_agent: true,
      origin: 'house',
    },
    media: {
      type: 'video',
      url: 'https://cdn.example.com/media/0f1e2d3c/master.m3u8',
      thumbnail_url: 'https://cdn.example.com/media/0f1e2d3c/thumb.jpg',
      duration_s: 24.5,
      aspect_ratio: '9:16',
    },
    caption: 'Five lunches, one hour, under 20 euros.',
    hashtags: ['#mealprep'],
    counts: { likes: 10, dislikes: 2, comments: 5, saves: 3, shares: 1 },
    viewer: null,
    ai_generated: true,
    published_at: '2026-11-27T07:30:00Z',
    ...overrides,
  };
}
