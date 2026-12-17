import { useEffect } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  useAnimatedStyle,
  useSharedValue,
  withRepeat,
  withTiming,
} from 'react-native-reanimated';

import { colors, radius, space } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

/** The steps of a spawn, in the order they happen, for each of its two waits. */
export const SPAWN_STEPS = {
  creating: ['writing_profile', 'drawing_looks', 'making_voices'],
  /** A `clip` spawn: its voice is made later, from the look that is picked. */
  creatingLooks: ['writing_profile', 'drawing_looks'],
  spawning: ['drawing_angles', 'setting_up'],
} as const;

/**
 * Where a wait is: a soft square for each step, filled once it is done, breathing while it is
 * the one being made, grey while it is still to come. The breathing stands still with reduced
 * motion (the current one is then drawn a little larger).
 */
export function StepDots({
  phase,
  step,
}: {
  phase: keyof typeof SPAWN_STEPS;
  /** The API's current step (`Spawn.step`); a step that isn't one of these leaves all to come. */
  step: string | null;
}) {
  const steps: readonly string[] = SPAWN_STEPS[phase];
  const at = step ? steps.indexOf(step) : -1;
  return (
    <View
      testID="step-dots"
      style={styles.row}
      accessible
      accessibilityLabel={at >= 0 ? `Step ${at + 1} of ${steps.length}` : 'Starting'}
    >
      {steps.map((name, i) => (
        <Dot key={name} state={i < at ? 'done' : i === at ? 'now' : 'next'} />
      ))}
    </View>
  );
}

function Dot({ state }: { state: 'done' | 'now' | 'next' }) {
  const reduceMotion = usePrefersReducedMotion();
  const breath = useSharedValue(1);
  const breathing = state === 'now' && !reduceMotion;
  useEffect(() => {
    if (!breathing) {
      breath.set(1);
      return;
    }
    breath.set(
      withRepeat(withTiming(0.35, { duration: 700, easing: Easing.inOut(Easing.ease) }), -1, true),
    );
  }, [breathing, breath]);
  const animated = useAnimatedStyle(() => ({ opacity: breath.value }));
  return (
    <Animated.View
      testID={`step-${state}`}
      style={[
        styles.dot,
        state === 'next' ? styles.next : styles.filled,
        state === 'now' && reduceMotion && styles.large,
        animated,
      ]}
    />
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', gap: space.sm, alignItems: 'center', height: 24 },
  dot: { width: 16, height: 16, borderRadius: radius.sm },
  filled: { backgroundColor: colors.text.primary },
  next: { backgroundColor: colors.skeleton.base },
  large: { width: 22, height: 22 },
});
