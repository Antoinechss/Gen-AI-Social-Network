import { useEffect } from 'react';
import { router } from 'expo-router';

import { hasSeenWelcome } from './onboarding';

/** Opens the welcome over the app at the first launch, once the app can navigate. */
export function useFirstLaunch(ready: boolean): void {
  useEffect(() => {
    if (!ready) return;
    let current = true;
    void hasSeenWelcome().then((seen) => {
      if (current && !seen) router.push('/welcome');
    });
    return () => {
      current = false;
    };
  }, [ready]);
}
