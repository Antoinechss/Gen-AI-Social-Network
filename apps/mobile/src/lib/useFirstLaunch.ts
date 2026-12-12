import { useEffect } from 'react';
import { router } from 'expo-router';

import { getStartChoice, hasSeenWelcome } from './onboarding';

/**
 * At the first launch, opens the start screen (spawn or watch) over the app, which then
 * leads to the AI notice. Someone who chose but never read the notice goes straight to it;
 * someone who read it (every returning user) sees neither.
 */
export function useFirstLaunch(ready: boolean): void {
  useEffect(() => {
    if (!ready) return;
    let current = true;
    void (async () => {
      if (await hasSeenWelcome()) return;
      const choice = await getStartChoice();
      if (current) router.push(choice ? '/welcome' : '/start');
    })();
    return () => {
      current = false;
    };
  }, [ready]);
}
