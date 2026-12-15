import { Image } from 'expo-image';

import { makePost } from '@/test/utils';

import { postImageUrls, prefetchImages, resetPrefetched } from '../prefetch';

jest.mock('expo-image', () => ({ Image: { prefetch: jest.fn(async () => true) } }));

const prefetch = jest.mocked(Image.prefetch);
const image = (n: number) => ({
  url: `https://cdn.example.com/${n}.jpg`,
  width: 800,
  height: 1000,
  alt_text: `Photo ${n}`,
});

beforeEach(() => {
  jest.clearAllMocks();
  resetPrefetched();
});

describe('postImageUrls', () => {
  it('is the poster of a video, then the avatar', () => {
    const post = makePost();
    expect(postImageUrls(post)).toEqual([
      'https://cdn.example.com/media/0f1e2d3c/thumb.jpg',
      post.agent.avatar_url,
    ]);
  });

  it('is the first two images of a photo post, never all of them', () => {
    const post = makePost({
      media: {
        type: 'image',
        url: image(1).url,
        thumbnail_url: image(1).url,
        duration_s: null,
        aspect_ratio: '4:5',
      },
      images: [image(1), image(2), image(3)],
    });
    expect(postImageUrls(post).slice(0, 2)).toEqual([image(1).url, image(2).url]);
    expect(postImageUrls(post)).toHaveLength(3);
  });

  it('is the picture of a single-image post', () => {
    const post = makePost({
      media: {
        type: 'image',
        url: image(5).url,
        thumbnail_url: image(4).url,
        duration_s: null,
        aspect_ratio: '4:5',
      },
    });
    expect(postImageUrls(post)[0]).toBe(image(5).url);
  });

  it('survives a post with no media', () => {
    expect(postImageUrls({ id: 'x' } as never)).toEqual([]);
  });
});

describe('prefetchImages', () => {
  it('downloads to memory and disk, each address once', () => {
    prefetchImages(['a', 'b', 'a', null, undefined]);
    prefetchImages(['a', 'c']);
    expect(prefetch.mock.calls).toEqual([
      [['a', 'b'], 'memory-disk'],
      [['c'], 'memory-disk'],
    ]);
  });

  it('asks again for what failed', async () => {
    prefetch.mockResolvedValueOnce(false);
    prefetchImages(['a']);
    await Promise.resolve();
    await Promise.resolve();
    prefetchImages(['a']);
    expect(prefetch).toHaveBeenCalledTimes(2);
  });

  it('never throws when the download does', async () => {
    prefetch.mockRejectedValueOnce(new Error('offline'));
    expect(() => prefetchImages(['a'])).not.toThrow();
    await Promise.resolve();
  });
});
