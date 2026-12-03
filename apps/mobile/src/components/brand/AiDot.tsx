import { useEffect } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated, {
  cancelAnimation,
  Easing,
  useAnimatedStyle,
  useSharedValue,
  withRepeat,
  withTiming,
} from 'react-native-reanimated';

import { aiDotSize } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

import { GradientView } from './GradientView';

export const AI_DOT_PULSE_MS = 2000;
export const AI_DOT_PULSE_SCALE = 2.6;

/**
 * The AI marker: an 8px gradient dot (the only circle in the identity), shown next
 * to every genial’s name. `pulse` adds a soft ring (scale 1 -> 2.6, fading out, 2 s
 * loop); keep it off inside lists. Reduced-motion users never see the pulse.
 */
export function AiDot({ pulse = false, size = aiDotSize }: { pulse?: boolean; size?: number }) {
  const reduceMotion = usePrefersReducedMotion();
  const animate = pulse && !reduceMotion;
  const progress = useSharedValue(0);

  useEffect(() => {
    if (animate) {
      progress.set(
        withRepeat(
          withTiming(1, { duration: AI_DOT_PULSE_MS, easing: Easing.out(Easing.quad) }),
          -1,
        ),
      );
    } else {
      cancelAnimation(progress);
      progress.set(0);
    }
    return () => cancelAnimation(progress);
  }, [animate, progress]);

  const ringStyle = useAnimatedStyle(() => ({
    opacity: 0.55 * (1 - progress.get()),
    transform: [{ scale: 1 + (AI_DOT_PULSE_SCALE - 1) * progress.get() }],
  }));

  const round = { width: size, height: size, borderRadius: size / 2 };
  return (
    <View
      accessible
      accessibilityRole="image"
      accessibilityLabel="AI genial"
      testID="ai-dot"
      style={[styles.container, round]}
    >
      {animate ? (
        <Animated.View testID="ai-dot-pulse" style={[StyleSheet.absoluteFill, ringStyle]}>
          <GradientView style={round} />
        </Animated.View>
      ) : null}
      <GradientView testID="ai-dot-fill" style={round} />
    </View>
  );
}

const styles = StyleSheet.create({
  container: { overflow: 'visible' },
});
