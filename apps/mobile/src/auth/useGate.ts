import { useCallback } from 'react';

import { isRestricted, isSignInRequired } from '@/api/errors';
import { notifyError, notifyRestricted } from '@/lib/notify';

import { requiresSignIn, type GatedAction } from './gating';
import { selectKind, useAuthStore } from './store';

/**
 * Runs `run` if the current session may perform `action`; otherwise opens the
 * sign-in prompt. Returns whether `run` was called.
 */
export function useGate(): (action: GatedAction, run: () => void) => boolean {
  const kind = useAuthStore(selectKind);
  const promptSignIn = useAuthStore((s) => s.promptSignIn);
  return useCallback(
    (action, run) => {
      if (requiresSignIn(action, kind)) {
        promptSignIn(action);
        return false;
      }
      run();
      return true;
    },
    [kind, promptSignIn],
  );
}

/**
 * `onError` for gated mutations: a `403 sign_in_required` from the server (e.g. a
 * stale session kind) opens the prompt, a sanction offers to show why, and anything
 * else is reported.
 */
export function handleGatedError(action: GatedAction) {
  return (error: unknown) => {
    if (isSignInRequired(error)) useAuthStore.getState().promptSignIn(action);
    else if (isRestricted(error)) notifyRestricted(error);
    else notifyError(error);
  };
}
