import { Platform } from 'react-native';

describe('FORM_KEYBOARD', () => {
  afterEach(() => jest.resetModules());

  it('moves the keyboard with the finger on iOS, and keeps taps working while it is up', () => {
    Platform.OS = 'ios';
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const { FORM_KEYBOARD } = require('@/lib/keyboard');
    expect(FORM_KEYBOARD).toEqual({
      keyboardDismissMode: 'interactive',
      keyboardShouldPersistTaps: 'handled',
      automaticallyAdjustKeyboardInsets: true,
    });
  });

  it('closes it as the drag starts on Android', () => {
    Platform.OS = 'android';
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const { FORM_KEYBOARD } = require('@/lib/keyboard');
    expect(FORM_KEYBOARD.keyboardDismissMode).toBe('on-drag');
    Platform.OS = 'ios';
  });
});
