import { StyleSheet } from 'react-native';
import Animated, { FadeInDown } from 'react-native-reanimated';

import type { Spawn } from '@/api/types';
import { useReduceTransparency } from '@/components/Glass';
import { Button, Text } from '@/components/ui';
import { STEP_TEXT } from '@/lib/spawn/problems';
import { usePrefersReducedMotion } from '@/theme/motion';

import { MosaicStage } from './MosaicStage';
import { SpawnProgress } from './SpawnProgress';

/**
 * While the looks and voices are made, or the genial is set up: a mosaic of pictures, and on
 * glass below it what is happening, how far along it is, and that leaving is fine.
 */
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
  // With Reduce Transparency the glass is a solid light panel: the words turn dark.
  const onLight = useReduceTransparency();
  const main = onLight ? 'primary' : 'onMedia';
  const muted = onLight ? 'secondary' : 'onMediaMuted';
  return (
    <MosaicStage>
      <Text variant="title" tone={main} style={styles.centered} accessibilityRole="header">
        {setting ? `Setting up ${spawn.name}…` : `Creating ${spawn.name}…`}
      </Text>
      {/* A new line eases in each time the step changes. */}
      <Animated.View
        key={spawn.step ?? 'none'}
        entering={reduceMotion ? undefined : FadeInDown.duration(260)}
      >
        <Text tone={muted} style={styles.centered}>
          {step ?? 'This takes a moment.'}
        </Text>
      </Animated.View>
      <SpawnProgress spawn={spawn} onLight={onLight} />
      <Text variant="small" tone={muted} style={styles.centered}>
        You can leave and come back.
      </Text>
      {trouble ? (
        <>
          <Text tone={main} style={styles.centered} accessibilityRole="alert">
            {trouble}
          </Text>
          {onRetry ? <Button title="Retry" variant="secondary" onPress={onRetry} /> : null}
        </>
      ) : null}
    </MosaicStage>
  );
}

const styles = StyleSheet.create({
  centered: { textAlign: 'center' },
});
