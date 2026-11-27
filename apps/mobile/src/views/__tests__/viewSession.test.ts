import { endViewSession, recordProgress, startViewSession } from '../viewSession';

const start = (mediaType: 'image' | 'video') =>
  startViewSession({ postId: 'p1', source: 'for_you', mediaType, now: 1_000, viewId: 'v1' });

describe('view sessions', () => {
  it('reports dwell time and completion 1 for an image', () => {
    expect(endViewSession(start('image'), 4_500)).toEqual({
      post_id: 'p1',
      view_id: 'v1',
      watch_time_ms: 3_500,
      completion: 1,
      source: 'for_you',
    });
  });

  it('reports the fraction of a video watched', () => {
    const session = start('video');
    recordProgress(session, 5, 20);
    recordProgress(session, 15, 20);
    expect(endViewSession(session, 16_000).completion).toBe(0.75);
  });

  it('counts loops of a looping video', () => {
    const session = start('video');
    recordProgress(session, 19.5, 20);
    recordProgress(session, 0.5, 20); // looped
    recordProgress(session, 10, 20);
    expect(endViewSession(session, 31_000).completion).toBe(1.5);
  });

  it('caps completion at 10 and reports 0 before the duration is known', () => {
    const looping = start('video');
    for (let i = 0; i < 12; i++) {
      recordProgress(looping, 1.5, 2);
      recordProgress(looping, 0, 2);
    }
    expect(endViewSession(looping, 2_000).completion).toBe(10);
    expect(endViewSession(start('video'), 2_000).completion).toBe(0);
  });

  it('generates a UUID v4 view_id by default', () => {
    const session = startViewSession({ postId: 'p1', source: 'saved', mediaType: 'image', now: 0 });
    expect(session.viewId).toMatch(
      /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/,
    );
  });
});
