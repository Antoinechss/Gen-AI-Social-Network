import * as Haptics from 'expo-haptics';

import { haptic } from '../haptics';

beforeEach(() => jest.clearAllMocks());

it('gives a light tap, a tick and a success', () => {
  haptic.tap();
  haptic.select();
  haptic.success();
  expect(Haptics.impactAsync).toHaveBeenCalledWith('light');
  expect(Haptics.selectionAsync).toHaveBeenCalledTimes(1);
  expect(Haptics.notificationAsync).toHaveBeenCalledWith('success');
});

it('never throws, whether the engine fails now or later', () => {
  jest.mocked(Haptics.impactAsync).mockRejectedValueOnce(new Error('no engine'));
  jest.mocked(Haptics.selectionAsync).mockImplementationOnce(() => {
    throw new Error('not linked');
  });
  expect(() => haptic.tap()).not.toThrow();
  expect(() => haptic.select()).not.toThrow();
});
