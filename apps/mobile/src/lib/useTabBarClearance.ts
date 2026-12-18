import { Platform } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

/** The floating glass bar's height above the home indicator, with a little air above it. */
const FLOATING_BAR = 32;

/** Whether the tab bar is the iOS 26 one, which floats over the screen instead of taking room. */
export function tabBarFloats(): boolean {
  return Platform.OS === 'ios' && Number.parseInt(String(Platform.Version), 10) >= 26;
}

/**
 * Room to leave at the bottom of a full-screen screen in the tabs (the feed), so what is
 * there stays clear of the tab bar. The floating bar of iOS 26 sits over the content; on
 * Android and older iPhones the bar takes its own room and the screen ends above it.
 */
export function useTabBarClearance(): number {
  const insets = useSafeAreaInsets();
  return tabBarFloats() ? insets.bottom + FLOATING_BAR : 0;
}
