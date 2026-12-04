import type { ReactNode } from 'react';
import { router } from 'expo-router';

import { Button, StateView } from './ui';

export const JOIN_MESSAGE = 'Get your seat. Like, comment and follow your favorite genials.';

/** The sign-up / log-in prompt, wherever a visitor needs an account. */
export function JoinShow({
  onMedia,
  fill,
  navigate = 'push',
  children,
}: {
  onMedia?: boolean;
  fill?: boolean;
  /** `replace` when the prompt itself is a sheet that should give way to sign-in. */
  navigate?: 'push' | 'replace';
  children?: ReactNode;
}) {
  const open = (mode: 'signup' | 'login') =>
    router[navigate]({ pathname: '/auth', params: { mode } });
  return (
    <StateView icon="ticket" message={JOIN_MESSAGE} onMedia={onMedia} fill={fill}>
      <Button title="Create account" variant="gradient" onPress={() => open('signup')} />
      <Button title="Log in" variant="secondary" onPress={() => open('login')} />
      {children}
    </StateView>
  );
}
