import { ApiError } from '@/api/errors';
import type { ViewEvent } from '@/api/types';

export interface ViewQueueOptions {
  /** Sends one batch (`POST /views`); rejects on failure. */
  send: (events: ViewEvent[]) => Promise<void>;
  /** Flush as soon as this many events are waiting. */
  flushAt?: number;
  /** Largest batch the API accepts. */
  maxBatch?: number;
  /** Oldest events are dropped beyond this, e.g. after a long time offline. */
  maxBuffered?: number;
  /** True when the app is not in the foreground: flush right away. */
  isBackground?: () => boolean;
}

export interface ViewQueue {
  enqueue: (event: ViewEvent) => void;
  /** Sends everything buffered, in batches; failed batches stay buffered for the next flush. */
  flush: () => Promise<void>;
  size: () => number;
}

/**
 * Buffers view events and sends them in batches (`POST /views`), to save battery
 * and network on a scroll-heavy feed. Retries are safe: the server ignores a
 * `view_id` it has already seen. A batch rejected as invalid (422) is dropped,
 * since resending it can't succeed.
 */
export function createViewQueue({
  send,
  flushAt = 20,
  maxBatch = 50,
  maxBuffered = 500,
  isBackground = () => false,
}: ViewQueueOptions): ViewQueue {
  let buffer: ViewEvent[] = [];
  let inflight: Promise<void> | null = null;

  const trim = () => {
    if (buffer.length > maxBuffered) buffer = buffer.slice(buffer.length - maxBuffered);
  };

  const drain = async () => {
    while (buffer.length > 0) {
      const batch = buffer.splice(0, maxBatch);
      try {
        await send(batch);
      } catch (error) {
        if (error instanceof ApiError && error.status === 422) {
          console.warn('View batch rejected as invalid; dropped', error);
          continue;
        }
        buffer = [...batch, ...buffer];
        trim();
        return;
      }
    }
  };

  const flush = (): Promise<void> => {
    inflight ??= drain().finally(() => {
      inflight = null;
    });
    return inflight;
  };

  return {
    enqueue(event) {
      buffer.push(event);
      trim();
      if (buffer.length >= flushAt || isBackground()) void flush();
    },
    flush,
    size: () => buffer.length,
  };
}
