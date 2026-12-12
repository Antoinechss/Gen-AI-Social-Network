import { router } from 'expo-router';

import { Button } from '@/components/ui';
import { resetOnboarding } from '@/lib/onboarding';

/**
 * Development builds only (`__DEV__` is false in published ones, so this renders nothing):
 * clears the stored start choice and AI-notice flag, then reopens the start screen.
 */
export function DevResetOnboarding() {
  if (!__DEV__) return null;
  return (
    <Button
      title="Reset onboarding (dev)"
      variant="secondary"
      onPress={() => {
        void resetOnboarding()
          .catch(() => undefined)
          .then(() => router.push('/start'));
      }}
    />
  );
}
