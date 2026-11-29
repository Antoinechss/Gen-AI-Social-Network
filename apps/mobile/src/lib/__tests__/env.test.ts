import {
  MOCK_MEDIA_ORIGIN,
  resolveApiTarget,
  resolveApiUrl,
  resolveMockHost,
  rewriteMockMedia,
} from '../env';

const PRISM_URL = 'http://127.0.0.1:4010';

describe('resolveApiTarget', () => {
  it('defaults to Prism', () => {
    expect(resolveApiTarget({})).toBe('prism');
    expect(resolveApiTarget({ apiTarget: ' ' })).toBe('prism');
  });

  it('accepts both targets and rejects typos', () => {
    expect(resolveApiTarget({ apiTarget: 'prism' })).toBe('prism');
    expect(resolveApiTarget({ apiTarget: ' api ' })).toBe('api');
    expect(() => resolveApiTarget({ apiTarget: 'apii' })).toThrow('EXPO_PUBLIC_API_TARGET');
  });
});

describe('resolveApiUrl', () => {
  it('defaults to local Prism', () => {
    expect(resolveApiUrl({})).toBe(PRISM_URL);
  });

  it('uses the mock host for a phone on the LAN', () => {
    expect(resolveApiUrl({ mockHost: '192.168.1.20' })).toBe('http://192.168.1.20:4010');
  });

  it('points at services/api, under /v0, on localhost or the LAN', () => {
    expect(resolveApiUrl({ apiTarget: 'api' })).toBe('http://127.0.0.1:8000/v0');
    expect(resolveApiUrl({ apiTarget: 'api', mockHost: '192.168.1.20' })).toBe(
      'http://192.168.1.20:8000/v0',
    );
  });

  it('lets an explicit API URL win, without a trailing slash', () => {
    expect(resolveApiUrl({ apiUrl: 'https://api.example.com/v0/', mockHost: '192.168.1.20' })).toBe(
      'https://api.example.com/v0',
    );
  });

  it('ignores blank values', () => {
    expect(resolveApiUrl({ apiUrl: ' ', mockHost: '' })).toBe(PRISM_URL);
  });
});

describe('resolveMockHost', () => {
  it('is only set for Prism on another host', () => {
    expect(resolveMockHost({ mockHost: ' 192.168.1.20 ' })).toBe('192.168.1.20');
    expect(resolveMockHost({ mockHost: '' })).toBeNull();
    expect(resolveMockHost({ apiTarget: 'api', mockHost: '192.168.1.20' })).toBeNull();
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
