import { useEffect } from 'react';
import { StyleSheet } from 'react-native';
import Animated, {
  runOnJS,
  useAnimatedStyle,
  useSharedValue,
  withDelay,
  withSequence,
  withSpring,
  withTiming,
} from 'react-native-reanimated';

import { colors } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';
import { mediaShadow } from '@/theme/shadows';

import { Icon } from './icons/Icon';

const SIZE = 96;

/**
 * The heart that pops where a double tap landed: it springs in a little past its size,
 * settles, and fades out, then says it is done. Under reduced motion it only fades in and
 * out, in place, with no scale.
 */
export function HeartPop({
  id,
  x,
  y,
  onDone,
}: {
  id: number;
  x: number;
  y: number;
  /** Called with `id` when the heart has faded (a stable function, or the animation restarts). */
  onDone: (id: number) => void;
}) {
  const reduceMotion = usePrefersReducedMotion();
  const scale = useSharedValue(reduceMotion ? 1 : 0.3);
  const opacity = useSharedValue(0);

  useEffect(() => {
    if (reduceMotion) {
      opacity.value = withSequence(
        withTiming(1, { duration: 120 }),
        withDelay(
          350,
          withTiming(0, { duration: 200 }, (done) => done && runOnJS(onDone)(id)),
        ),
      );
      return;
    }
    opacity.value = withSequence(
      withTiming(1, { duration: 80 }),
      withDelay(
        420,
        withTiming(0, { duration: 220 }, (done) => done && runOnJS(onDone)(id)),
      ),
    );
    scale.value = withSequence(
      withSpring(1.25, { damping: 6, stiffness: 260 }),
      withSpring(1, { damping: 12, stiffness: 220 }),
    );
  }, [reduceMotion, onDone, id, opacity, scale]);

  const animated = useAnimatedStyle(() => ({
    opacity: opacity.value,
    transform: [{ scale: scale.value }],
  }));

  return (
    <Animated.View
      testID="heart-pop"
      pointerEvents="none"
      style={[styles.heart, { left: x - SIZE / 2, top: y - SIZE / 2 }, animated, mediaShadow.icon]}
    >
      <Icon name="heart" size={SIZE} color={colors.text.onMedia} filled />
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  heart: { position: 'absolute', width: SIZE, height: SIZE },
});
