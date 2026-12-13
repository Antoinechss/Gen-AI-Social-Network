import { RequestTimeout, describeError } from '../errors';
import { withTimeout } from '../timeout';

beforeEach(() => jest.useFakeTimers());
afterEach(() => jest.useRealTimers());

describe('withTimeout', () => {
  it('returns what the request returns, and leaves no timer behind', async () => {
    await expect(withTimeout(20_000, async () => 'done')).resolves.toBe('done');
    expect(jest.getTimerCount()).toBe(0);
  });

  it('passes the request errors on untouched', async () => {
    await expect(
      withTimeout(20_000, async () => {
        throw new TypeError('Network request failed');
      }),
    ).rejects.toThrow('Network request failed');
  });

  it('gives up on a request that never answers, and aborts it', async () => {
    let aborted = false;
    const waiting = withTimeout(
      20_000,
      (signal) =>
        new Promise<never>(() => {
          signal.addEventListener('abort', () => (aborted = true));
        }),
    );
    const outcome = expect(waiting).rejects.toBeInstanceOf(RequestTimeout);
    await jest.advanceTimersByTimeAsync(20_000);
    await outcome;
    expect(aborted).toBe(true);
  });

  it('is described as a connection problem, in words', () => {
    expect(describeError(new RequestTimeout())).toEqual({
      icon: 'antenna',
      message: 'This is taking too long. Check your connection and try again.',
    });
  });
});
