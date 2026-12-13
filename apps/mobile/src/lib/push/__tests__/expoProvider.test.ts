import { Platform } from 'react-native';
import * as Notifications from 'expo-notifications';

import { createExpoPushProvider, CHANNEL_ID } from '../expoProvider';

jest.mock('expo-constants', () => ({
  __esModule: true,
  default: {
    expoConfig: { extra: { eas: { projectId: '4454c460-6a2e-4183-9c2f-a12b47cdb0e8' } } },
  },
}));

const mocked = jest.mocked(Notifications);
const setOS = (os: string) => Object.defineProperty(Platform, 'OS', { get: () => os });

afterEach(() => setOS('ios'));

describe('the expo-notifications adapter', () => {
  it('has no provider where there is no push service', () => {
    setOS('web');
    expect(createExpoPushProvider()).toBeNull();
  });

  it('reads and asks for the permission, whatever the library calls it', async () => {
    const provider = createExpoPushProvider()!;
    mocked.getPermissionsAsync.mockResolvedValueOnce({ status: 'granted' } as never);
    expect(await provider.permission()).toBe('granted');
    mocked.requestPermissionsAsync.mockResolvedValueOnce({ status: 'denied' } as never);
    expect(await provider.ask()).toBe('denied');
    mocked.getPermissionsAsync.mockResolvedValueOnce({ status: 'something-new' } as never);
    expect(await provider.permission()).toBe('denied');
  });

  it('gets the token for the app’s EAS project', async () => {
    const provider = createExpoPushProvider()!;
    expect(provider.platform).toBe('ios');
    expect(await provider.token()).toBe('ExponentPushToken[testtesttesttesttest]');
    expect(mocked.getExpoPushTokenAsync).toHaveBeenCalledWith({
      projectId: '4454c460-6a2e-4183-9c2f-a12b47cdb0e8',
    });
    expect(mocked.setNotificationChannelAsync).not.toHaveBeenCalled();
  });

  it('makes the Android channel first, and has no token when the service refuses', async () => {
    setOS('android');
    const provider = createExpoPushProvider()!;
    expect(provider.platform).toBe('android');
    await provider.token();
    expect(mocked.setNotificationChannelAsync).toHaveBeenCalledWith(
      CHANNEL_ID,
      expect.objectContaining({ importance: 3 }),
    );
    mocked.getExpoPushTokenAsync.mockRejectedValueOnce(new Error('no service'));
    expect(await provider.token()).toBeNull();
  });

  it('shows a push that arrives while the app is open', async () => {
    createExpoPushProvider();
    const handler = mocked.setNotificationHandler.mock.calls.at(-1)?.[0];
    expect(await handler?.handleNotification({} as never)).toMatchObject({
      shouldShowBanner: true,
      shouldPlaySound: false,
    });
  });
});
