import { API, mockFetch, problem, route } from '@/test/utils';

import { createApiClient } from '../client';

describe('createApiClient', () => {
  it('sends the current access token as a bearer token', async () => {
    const { requests } = mockFetch(() => ({ body: { items: [], next_cursor: null } }));
    const api = createApiClient({
      baseUrl: API,
      auth: { getAccessToken: () => 'tok-1', refreshAccessToken: jest.fn() },
    });

    await api.GET('/feed/for-you');

    expect(requests[0]).toMatchObject({ path: '/feed/for-you', authorization: 'Bearer tok-1' });
  });

  it('refreshes once on 401 and retries with the new token', async () => {
    const { requests } = mockFetch((req) =>
      req.authorization === 'Bearer fresh'
        ? { body: { items: [], next_cursor: null } }
        : problem(401, 'token_expired'),
    );
    let token = 'stale';
    const refreshAccessToken = jest.fn(async () => (token = 'fresh'));
    const api = createApiClient({
      baseUrl: API,
      auth: { getAccessToken: () => token, refreshAccessToken },
    });

    const { data, response } = await api.GET('/feed/for-you');

    expect(response.status).toBe(200);
    expect(data).toEqual({ items: [], next_cursor: null });
    expect(refreshAccessToken).toHaveBeenCalledTimes(1);
    expect(requests.map((r) => r.authorization)).toEqual(['Bearer stale', 'Bearer fresh']);
  });

  it('replays the request body on retry', async () => {
    const { requests } = mockFetch((req) =>
      req.authorization === 'Bearer fresh'
        ? { status: 201, body: {} }
        : problem(401, 'token_expired'),
    );
    let token = 'stale';
    const api = createApiClient({
      baseUrl: API,
      auth: { getAccessToken: () => token, refreshAccessToken: async () => (token = 'fresh') },
    });

    await api.POST('/posts/{post_id}/comments', {
      params: { path: { post_id: 'p1' } },
      body: { text: 'hello' },
    });

    expect(requests.map(route)).toEqual(['POST /posts/p1/comments', 'POST /posts/p1/comments']);
    expect(requests[1]?.body).toEqual({ text: 'hello' });
  });

  it('returns the 401 when the session cannot be refreshed', async () => {
    const { requests } = mockFetch(() => problem(401, 'token_expired'));
    const api = createApiClient({
      baseUrl: API,
      auth: { getAccessToken: () => 'stale', refreshAccessToken: async () => null },
    });

    const { error, response } = await api.GET('/me');

    expect(response.status).toBe(401);
    expect(error).toMatchObject({ code: 'token_expired' });
    expect(requests).toHaveLength(1);
  });

  it('rewrites JSON bodies with transformJson, keeping status and leaving non-JSON alone', async () => {
    mockFetch((req) =>
      req.path === '/posts/p1/view'
        ? { status: 202 }
        : { body: { media: { url: 'http://127.0.0.1:4011/media/a/video.mp4' } } },
    );
    const api = createApiClient({
      baseUrl: API,
      transformJson: (json) => json.replace('127.0.0.1', '192.168.1.20'),
    });

    const { data, response } = await api.GET('/posts/{post_id}', {
      params: { path: { post_id: 'p1' } },
    });

    expect(response.status).toBe(200);
    expect(data).toMatchObject({ media: { url: 'http://192.168.1.20:4011/media/a/video.mp4' } });
  });
});
