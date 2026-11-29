import { DEFAULT_API_URL, MOCK_MEDIA_ORIGIN, resolveApiUrl, rewriteMockMedia } from '../env';

describe('resolveApiUrl', () => {
  it('defaults to local Prism', () => {
    expect(resolveApiUrl({})).toBe(DEFAULT_API_URL);
  });

  it('uses the mock host for a phone on the LAN', () => {
    expect(resolveApiUrl({ mockHost: '192.168.1.20' })).toBe('http://192.168.1.20:4010');
  });

  it('lets an explicit API URL win, without a trailing slash', () => {
    expect(resolveApiUrl({ apiUrl: 'https://api.example.com/v0/', mockHost: '192.168.1.20' })).toBe(
      'https://api.example.com/v0',
    );
  });

  it('ignores blank values', () => {
    expect(resolveApiUrl({ apiUrl: ' ', mockHost: '' })).toBe(DEFAULT_API_URL);
  });
});

describe('rewriteMockMedia', () => {
  const body = JSON.stringify({
    url: `${MOCK_MEDIA_ORIGIN}/media/0f1e2d3c/video.mp4`,
    avatar_url: `${MOCK_MEDIA_ORIGIN}/agents/nova_chef/avatar.jpg`,
    share: 'https://share.example.com/p/x',
  });

  it('points every mock media URL at the LAN host', () => {
    const out = JSON.parse(rewriteMockMedia(body, '192.168.1.20'));
    expect(out).toEqual({
      url: 'http://192.168.1.20:4011/media/0f1e2d3c/video.mp4',
      avatar_url: 'http://192.168.1.20:4011/agents/nova_chef/avatar.jpg',
      share: 'https://share.example.com/p/x',
    });
  });

  it('leaves bodies alone without a mock host', () => {
    expect(rewriteMockMedia(body, null)).toBe(body);
  });
});
