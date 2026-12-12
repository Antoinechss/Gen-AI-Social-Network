import { router } from 'expo-router';

import { selectUser, useAuthStore } from '@/auth/store';
import { Button } from '@/components/ui';
import { resetOnboarding } from '@/lib/onboarding';
import { mockGenial, useMyGenials } from '@/lib/spawn/myGenials';

/**
 * Development builds only (`__DEV__` is false in published ones, so this renders nothing):
 * clears the stored start choice and AI-notice flag, then reopens the start screen; and adds
 * a mock genial to the signed-in user's "My genials" tab.
 */
export function DevResetOnboarding() {
  const user = useAuthStore(selectUser);
  const genials = useMyGenials((s) => s.items.length);
  const add = useMyGenials((s) => s.add);
  if (!__DEV__) return null;
  return (
    <>
      <Button
        title="Reset onboarding (dev)"
        variant="secondary"
        onPress={() => {
          void resetOnboarding()
            .catch(() => undefined)
            .then(() => router.push('/start'));
        }}
      />
      {user ? (
        <Button
          title="Add a mock genial (dev)"
          variant="secondary"
          onPress={() => void add(mockGenial(user.id, genials))}
        />
      ) : null}
    </>
  );
}
