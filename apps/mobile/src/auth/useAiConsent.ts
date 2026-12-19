import { useCallback, useEffect, useRef } from 'react';
import { router } from 'expo-router';
import { useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/api';
import { unwrap } from '@/api/errors';
import { queryKeys } from '@/api/queryKeys';
import type { Me } from '@/api/types';
import { AI_CONSENT_VERSION, clearAiConsent, hasAiConsent, holdForConsent } from '@/lib/aiConsent';

import { selectUser, useAuthStore } from './store';

/** For how long what `GET /me` said is taken as it is, without asking again. */
const FRESH_MS = 30 * 1000;

/** The account's answer is the one that counts; the phone's copy only when the server doesn't
 * say (an older server, or no answer). */
function mustAsk(owner: string, me: Me | undefined): boolean {
  if (me?.ai_consent === undefined) return !hasAiConsent(owner);
  if (me.ai_consent?.version === AI_CONSENT_VERSION) return false;
  clearAiConsent(owner);
  return true;
}

/**
 * Runs `run` once the person has agreed to AI providers reading their words: at once if they
 * have, otherwise after "Agree" on the sheet. Goes inside `useGate`, which makes sure there is
 * an account first.
 */
export function useAiConsent(): (run: () => void) => void {
  const owner = useAuthStore(selectUser)?.id;
  const queryClient = useQueryClient();
  const checking = useRef(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  return useCallback(
    (run) => {
      if (!owner) return;
      const decide = (me: Me | undefined) => {
        if (!mustAsk(owner, me)) run();
        else if (holdForConsent(owner, run)) router.push('/ai-consent');
      };
      const kept = queryClient.getQueryState<Me>(queryKeys.me);
      if (kept?.data && Date.now() - kept.dataUpdatedAt < FRESH_MS) {
        decide(kept.data);
        return;
      }
      // A second press while the account is being read would do the thing twice.
      if (checking.current) return;
      checking.current = true;
      void queryClient
        .fetchQuery({
          queryKey: queryKeys.me,
          queryFn: () => unwrap(api.GET('/me')),
          staleTime: 0,
          retry: false,
          // Kept like any account read, even with no screen watching it.
          gcTime: 5 * 60 * 1000,
        })
        .catch(() => kept?.data)
        .then((me) => {
          checking.current = false;
          // Gone from the screen meanwhile: nothing starts behind their back.
          if (mounted.current) decide(me);
        });
    },
    [owner, queryClient],
  );
}
