import { ApiError } from '@/api/errors';
import type { ViewEvent } from '@/api/types';

import { createViewQueue } from '../viewQueue';

const event = (n: number): ViewEvent => ({
  post_id: '0f1e2d3c-4b5a-4968-8776-655443322110',
  view_id: `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`,
  watch_time_ms: 1000,
  completion: 1,
  source: 'for_you',
});

describe('createViewQueue', () => {
  it('buffers until flushAt events, then sends them in one batch', async () => {
    const send = jest.fn(async () => undefined);
    const queue = createViewQueue({ send, flushAt: 3 });

    queue.enqueue(event(1));
    queue.enqueue(event(2));
    expect(send).not.toHaveBeenCalled();
    queue.enqueue(event(3));
    await queue.flush();

    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith([event(1), event(2), event(3)]);
    expect(queue.size()).toBe(0);
  });

  it('flushes immediately when the app is in the background', async () => {
    const send = jest.fn(async () => undefined);
    const queue = createViewQueue({ send, isBackground: () => true });

    queue.enqueue(event(1));
    await queue.flush();

    expect(send).toHaveBeenCalledWith([event(1)]);
  });

  it('splits into batches of at most maxBatch', async () => {
    const send = jest.fn<Promise<void>, [ViewEvent[]]>().mockResolvedValue(undefined);
    const queue = createViewQueue({ send, flushAt: 1000, maxBatch: 50 });
    for (let i = 0; i < 120; i++) queue.enqueue(event(i));

    await queue.flush();

    expect(send.mock.calls.map(([batch]) => batch.length)).toEqual([50, 50, 20]);
  });

  it('keeps a failed batch for the next flush (view_id makes the resend idempotent)', async () => {
    jest.spyOn(console, 'warn').mockImplementation(() => undefined);
    const send = jest
      .fn<Promise<void>, [ViewEvent[]]>()
      .mockRejectedValueOnce(new TypeError('Network request failed'))
      .mockResolvedValue(undefined);
    const queue = createViewQueue({ send, flushAt: 1000 });
    queue.enqueue(event(1));

    await queue.flush();
    expect(queue.size()).toBe(1);
    queue.enqueue(event(2));
    await queue.flush();

    expect(send).toHaveBeenLastCalledWith([event(1), event(2)]);
    expect(queue.size()).toBe(0);
  });

  it('drops a batch rejected as invalid (422) instead of retrying it forever', async () => {
    jest.spyOn(console, 'warn').mockImplementation(() => undefined);
    const send = jest.fn(async () => {
      throw new ApiError(422, null);
    });
    const queue = createViewQueue({ send, flushAt: 1000 });
    queue.enqueue(event(1));

    await queue.flush();

    expect(queue.size()).toBe(0);
  });

  it('caps the buffer, dropping the oldest events', async () => {
    const send = jest.fn(async () => {
      throw new TypeError('offline');
    });
    const queue = createViewQueue({ send, flushAt: 1000, maxBuffered: 3 });
    for (let i = 1; i <= 5; i++) queue.enqueue(event(i));

    expect(queue.size()).toBe(3);
    await queue.flush();
    expect(send).toHaveBeenCalledWith([event(3), event(4), event(5)]);
  });

  it('shares one in-flight flush between callers', async () => {
    let release!: () => void;
    const send = jest.fn(() => new Promise<void>((resolve) => (release = resolve)));
    const queue = createViewQueue({ send, flushAt: 1000 });
    queue.enqueue(event(1));

    const first = queue.flush();
    const second = queue.flush();
    release();
    await Promise.all([first, second]);

    expect(send).toHaveBeenCalledTimes(1);
  });
});
