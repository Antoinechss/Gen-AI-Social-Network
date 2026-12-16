import { RequestTimeout } from './errors';

/** How long a spawn call waits for an answer before it says so. */
export const SPAWN_TIMEOUT_MS = 20_000;

/** How long any other read waits, unless its caller sets a limit of its own. */
export const READ_TIMEOUT_MS = 15_000;

/**
 * Runs a request and gives up after `ms`: the request is aborted (`signal`, which `fetch`
 * honours) and the caller gets a `RequestTimeout`, even if the network layer never answers,
 * so a screen can't wait forever on a bad connection.
 */
export async function withTimeout<T>(
  ms: number,
  run: (signal: AbortSignal) => Promise<T>,
): Promise<T> {
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  const expired = new Promise<never>((_, reject) => {
    timer = setTimeout(() => {
      controller.abort();
      reject(new RequestTimeout());
    }, ms);
  });
  const request = run(controller.signal);
  // If the timeout wins, the request's own failure (an abort) is of no interest.
  request.catch(() => undefined);
  try {
    return await Promise.race([request, expired]);
  } finally {
    clearTimeout(timer);
  }
}
