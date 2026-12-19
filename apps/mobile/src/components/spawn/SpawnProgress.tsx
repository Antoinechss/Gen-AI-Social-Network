import { useEffect } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  useAnimatedStyle,
  useSharedValue,
  withRepeat,
  withTiming,
} from 'react-native-reanimated';

import type { Spawn } from '@/api/types';
import { Text } from '@/components/ui';
import { STAGES, stageOf } from '@/lib/spawn/stages';
import { colors, radius, space } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

/**
 * Looks → Voice → Intro → Ready, from where the API says the spawn is. The stage being made
 * breathes; under Reduce Motion it stands still.
 */
export function SpawnProgress({
  spawn,
  onLight = false,
}: {
  spawn: Pick<Spawn, 'status' | 'step' | 'chosen_look_id'>;
  /** Drawn in ink on a light surface; in white over a picture otherwise. */
  onLight?: boolean;
}) {
  return <StepLine testID="spawn-progress" steps={STAGES} at={stageOf(spawn)} onLight={onLight} />;
}

/** Steps in a row: those done, the one being done (`at`), those to come. `at` past the last
 * one means they are all done. */
export function StepLine({
  steps,
  at,
  onLight = false,
  testID,
}: {
  steps: readonly string[];
  at: number;
  onLight?: boolean;
  testID?: string;
}) {
  return (
    <View
      testID={testID}
      style={styles.row}
      accessible
      accessibilityRole="progressbar"
      accessibilityLabel={
        at < steps.length
          ? `Step ${at + 1} of ${steps.length}: ${steps[at]}`
          : `All ${steps.length} steps done: ${steps[steps.length - 1]}`
      }
    >
      {steps.map((name, i) => (
        <View key={name} style={styles.stage}>
          <Bar state={i < at ? 'done' : i === at ? 'now' : 'next'} onLight={onLight} />
          <Text
            variant={i === at ? 'smallStrong' : 'small'}
            tone={
              onLight ? (i > at ? 'secondary' : 'primary') : i > at ? 'onMediaMuted' : 'onMedia'
            }
          >
            {name}
          </Text>
        </View>
      ))}
    </View>
  );
}

function Bar({ state, onLight }: { state: 'done' | 'now' | 'next'; onLight: boolean }) {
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
      testID={`stage-${state}`}
      style={[
        styles.bar,
        state === 'next'
          ? onLight
            ? styles.nextOnLight
            : styles.next
          : onLight
            ? styles.filledOnLight
            : styles.filled,
        animated,
      ]}
    />
  );
}

const styles = StyleSheet.create({
  row: { alignSelf: 'stretch', flexDirection: 'row', gap: space.sm },
  stage: { flex: 1, alignItems: 'center', gap: space.xs },
  bar: { alignSelf: 'stretch', height: 6, borderRadius: radius.sm },
  filled: { backgroundColor: colors.text.onMedia },
  next: { backgroundColor: colors.glass.edge },
  filledOnLight: { backgroundColor: colors.ink },
  nextOnLight: { backgroundColor: colors.skeleton.base },
});
