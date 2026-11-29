import type { TextStyle, ViewStyle } from 'react-native';

import { colors } from './tokens';

/**
 * Soft shadows for content drawn over media, so icons and counts stay readable on
 * bright frames. `filter: dropShadow` follows the icon's shape on iOS and Android.
 */
export const mediaShadow = {
  text: {
    textShadowColor: colors.mediaShadow,
    textShadowOffset: { width: 0, height: 1 },
    textShadowRadius: 3,
  } satisfies TextStyle,
  icon: {
    filter: [
      { dropShadow: { offsetX: 0, offsetY: 1, standardDeviation: 3, color: colors.mediaShadow } },
    ],
  } satisfies ViewStyle,
};
