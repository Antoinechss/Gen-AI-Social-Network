import { colors } from '@/theme';

/**
 * The header of a screen that is a post full screen: nothing but the back button, over the
 * media, which runs up behind the status bar. The background has to be said: the app's
 * headers are light by default, and a transparent header keeps that colour otherwise.
 */
export const mediaHeader = {
  title: '',
  headerTransparent: true,
  headerStyle: { backgroundColor: 'transparent' },
  headerTintColor: colors.text.onMedia,
  contentStyle: { backgroundColor: colors.bg.media },
} as const;
