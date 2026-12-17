import { StyleSheet, View } from 'react-native';

import type { Spawn } from '@/api/types';
import Animated, { FadeInDown } from 'react-native-reanimated';

import { Button, Text } from '@/components/ui';
import { STEP_TEXT } from '@/lib/spawn/problems';
import { colors, space } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

import { StepDots } from './StepDots';

/** While the looks and voices are made, or the genial is set up: what is happening, and that
 * leaving is fine (a notification says when it is ready). */
export function SpawnWaiting({
  spawn,
  trouble,
  onRetry,
}: {
  spawn: Spawn;
  /** The last read of the spawn failed: what to say. */
  trouble?: string | null;
  onRetry?: () => void;
}) {
  const setting = spawn.status === 'spawning';
  const step = spawn.step ? STEP_TEXT[spawn.step] : null;
  const reduceMotion = usePrefersReducedMotion();
  return (
    <View style={styles.container} accessibilityLiveRegion="polite">
      <View style={styles.dots}>
        <StepDots
          phase={setting ? 'spawning' : spawn.voice_kind === 'clip' ? 'creatingLooks' : 'creating'}
          step={spawn.step ?? null}
        />
      </View>
      <View style={styles.text}>
        <Text variant="heading" style={styles.centered}>
          {setting ? `Setting up ${spawn.name}…` : `Creating ${spawn.name}…`}
        </Text>
        {/* A new line eases in each time the step changes. */}
        <Animated.View
          key={spawn.step ?? 'none'}
          entering={reduceMotion ? undefined : FadeInDown.duration(260)}
        >
          <Text tone="secondary" style={styles.centered}>
            {step ?? 'This takes a moment.'}
          </Text>
        </Animated.View>
        <Text variant="small" tone="secondary" style={styles.centered}>
          You can leave: we’ll tell you when it’s ready.
        </Text>
        {trouble ? (
          <>
            <Text style={styles.centered} accessibilityRole="alert">
              {trouble}
            </Text>
            {onRetry ? <Button title="Retry" variant="secondary" onPress={onRetry} /> : null}
          </>
        ) : null}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg.base, justifyContent: 'center' },
  dots: { alignItems: 'center' },
  text: { gap: space.sm, padding: space.xl, alignItems: 'center' },
  centered: { textAlign: 'center' },
});
