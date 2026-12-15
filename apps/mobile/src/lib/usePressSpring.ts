import { useAnimatedStyle, useSharedValue, withSpring } from 'react-native-reanimated';

import { usePrefersReducedMotion } from '@/theme/motion';

/**
 * The little give of a control under the finger: it shrinks a touch on press and springs
 * back with a tiny overshoot on release, the way iOS buttons do. Under reduced motion it
 * doesn't move (the dimming still answers the touch).
 */
export function usePressSpring(to: number) {
  const reduceMotion = usePrefersReducedMotion();
  const scale = useSharedValue(1);
  const style = useAnimatedStyle(() => ({ transform: [{ scale: scale.value }] }));
  return {
    style,
    pressIn: () => {
      if (!reduceMotion) scale.set(withSpring(to, { damping: 20, stiffness: 420 }));
    },
    pressOut: () => {
      scale.set(withSpring(1, { damping: 11, stiffness: 320 }));
    },
  };
}
