import { Platform } from 'react-native';

/**
 * For every scrolling form and list that has an input: pulling down moves the keyboard with the
 * finger (iOS; Android closes it as the drag starts), a tap on a button works while it is up,
 * and the content makes room for it.
 *
 * What this can't do without a native keyboard library (react-native-keyboard-controller is
 * in Expo Go but isn't an Expo package, so it isn't added): keep an input that sits outside the
 * scroll view (the comment box) glued to the keyboard while it is dragged. That box moves when the
 * drag ends.
 */
export const FORM_KEYBOARD = {
  keyboardDismissMode: Platform.OS === 'ios' ? 'interactive' : 'on-drag',
  keyboardShouldPersistTaps: 'handled',
  automaticallyAdjustKeyboardInsets: true,
} as const;
