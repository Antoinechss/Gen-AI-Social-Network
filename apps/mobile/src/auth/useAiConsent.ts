import { useCallback } from 'react';
import { router } from 'expo-router';

import { hasAiConsent, holdForConsent } from '@/lib/aiConsent';

import { selectUser, useAuthStore } from './store';

/**
 * Runs `run` once the person has agreed to AI providers reading their words: at once if they
 * have, otherwise after "Agree" on the sheet. Goes inside `useGate`, which makes sure there is
 * an account first.
 */
export function useAiConsent(): (run: () => void) => void {
  const owner = useAuthStore(selectUser)?.id;
  return useCallback(
    (run) => {
      if (!owner) return;
      if (hasAiConsent(owner)) run();
      else if (holdForConsent(owner, run)) router.push('/ai-consent');
    },
    [owner],
  );
}
