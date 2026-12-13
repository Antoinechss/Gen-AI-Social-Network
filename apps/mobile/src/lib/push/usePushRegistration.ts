import { useEffect } from 'react';

import { selectUser, useAuthStore } from '@/auth/store';

import { createExpoPushProvider } from './expoProvider';
import { getPushProvider, setPushProvider } from './provider';
import { refreshPushToken } from './register';

/** Sends the phone's push token whenever a person signs in or opens the app signed in, if they
 * already allowed notifications. It never asks: that happens when a spawn starts. */
export function usePushRegistration(): void {
  const userId = useAuthStore(selectUser)?.id;
  useEffect(() => {
    if (!getPushProvider()) setPushProvider(createExpoPushProvider());
  }, []);
  useEffect(() => {
    if (userId) void refreshPushToken();
  }, [userId]);
}
