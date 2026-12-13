import { useRef } from 'react';

import { ApiError } from '@/api/errors';

import { uuidv4 } from './uuid';

/**
 * One `Idempotency-Key` per purchase attempt. A retry after a lost connection or a timeout
 * reuses it (the server may have done it already, and does it once); anything that was
 * answered, a success or a refusal, is over, so the next press is a new attempt.
 */
export function useAttemptKey(): { key: () => string; settle: (error?: unknown) => void } {
  const current = useRef(uuidv4());
  return {
    key: () => current.current,
    settle: (error) => {
      if (error === undefined || error instanceof ApiError) current.current = uuidv4();
    },
  };
}
