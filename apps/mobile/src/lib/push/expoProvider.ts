import { Platform } from 'react-native';
import Constants from 'expo-constants';
import * as Notifications from 'expo-notifications';
import { AndroidImportance } from 'expo-notifications';

import type { PushPermission, PushProvider } from './provider';

/** The Android channel the pushes arrive on (Android 8 and later need one). */
export const CHANNEL_ID = 'default';

const PERMISSIONS: Record<string, PushPermission> = {
  granted: 'granted',
  denied: 'denied',
  undetermined: 'undetermined',
};

const toPermission = (status: string): PushPermission => PERMISSIONS[status] ?? 'denied';

/** The EAS project the token is attributed to (app.json `extra.eas.projectId`). */
function projectId(): string | undefined {
  const eas = Constants.expoConfig?.extra?.eas as { projectId?: string } | undefined;
  return Constants.easConfig?.projectId ?? eas?.projectId;
}

/**
 * The push service of this phone, through expo-notifications. Null where there is none (the
 * web). A push that arrives while the app is open still shows as a banner.
 */
export function createExpoPushProvider(): PushProvider | null {
  if (Platform.OS !== 'ios' && Platform.OS !== 'android') return null;
  const platform = Platform.OS;
  Notifications.setNotificationHandler({
    handleNotification: async () => ({
      shouldShowBanner: true,
      shouldShowList: true,
      shouldPlaySound: false,
      shouldSetBadge: false,
    }),
  });
  return {
    platform,
    permission: async () => toPermission((await Notifications.getPermissionsAsync()).status),
    ask: async () => toPermission((await Notifications.requestPermissionsAsync()).status),
    token: async () => {
      if (platform === 'android') {
        await Notifications.setNotificationChannelAsync(CHANNEL_ID, {
          name: 'Genials',
          importance: AndroidImportance.DEFAULT,
        });
      }
      const id = projectId();
      if (!id) return null;
      try {
        return (await Notifications.getExpoPushTokenAsync({ projectId: id })).data;
      } catch {
        // A simulator, or Expo Go on Android (remote pushes aren't there): no token.
        return null;
      }
    },
  };
}
