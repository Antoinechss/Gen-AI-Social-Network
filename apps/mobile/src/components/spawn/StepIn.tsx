import type { ReactNode } from 'react';
import { StyleSheet } from 'react-native';
import Animated, { FadeInDown } from 'react-native-reanimated';

import { usePrefersReducedMotion } from '@/theme/motion';

/**
 * One step of the spawn (the form, the wait, the pick, done): it eases in from a little below
 * when it appears, so moving on feels like going somewhere. With reduced motion it just appears.
 */
export function StepIn({ children }: { children: ReactNode }) {
  const reduceMotion = usePrefersReducedMotion();
  return (
    <Animated.View
      style={styles.fill}
      entering={reduceMotion ? undefined : FadeInDown.duration(320)}
    >
      {children}
    </Animated.View>
  );
}

const styles = StyleSheet.create({ fill: { flex: 1 } });
