import { useCallback, useEffect, useState } from 'react';

/** A video that should be playing but is not: how long, as the person sees it. */
export type Stall = 'none' | 'loading' | 'retry';

/** Slower than this to start, a loader shows over the poster. */
export const LOADER_AFTER_MS = 1000;
/** Slower than this, the video is offered again with Retry. */
export const RETRY_AFTER_MS = 15000;

/**
 * `waiting`: the video is asked to play and is not playing yet (or stopped to buffer). `failed`:
 * the player gave up, so Retry shows at once. `restart` begins the count again after a Retry.
 */
export function useStall(waiting: boolean, failed: boolean) {
  const [stage, setStage] = useState<Stall>('none');
  const [attempt, setAttempt] = useState(0);
  if (!waiting && stage !== 'none') setStage('none');

  useEffect(() => {
    if (!waiting) return;
    const loader = setTimeout(
      () => setStage((was) => (was === 'none' ? 'loading' : was)),
      LOADER_AFTER_MS,
    );
    const retry = setTimeout(() => setStage('retry'), RETRY_AFTER_MS);
    return () => {
      clearTimeout(loader);
      clearTimeout(retry);
    };
  }, [waiting, attempt]);

  const restart = useCallback(() => {
    setStage('none');
    setAttempt((count) => count + 1);
  }, []);

  const stall: Stall = waiting && failed ? 'retry' : stage;
  return { stall, restart };
}
