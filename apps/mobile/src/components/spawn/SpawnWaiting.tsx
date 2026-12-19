import { StyleSheet, View } from 'react-native';
import { LinearGradient } from 'expo-linear-gradient';
import Animated, { FadeInDown } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import type { Spawn } from '@/api/types';
import { GlassSurface, useReduceTransparency } from '@/components/Glass';
import { Button, Text } from '@/components/ui';
import { STEP_TEXT } from '@/lib/spawn/problems';
import { colors, radius, space } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

import { SpawnProgress } from './SpawnProgress';
import { WaitingMosaic } from './WaitingMosaic';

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
  const insets = useSafeAreaInsets();
  const main = onLight ? 'primary' : 'onMedia';
  const muted = onLight ? 'secondary' : 'onMediaMuted';
  return (
    <View style={styles.container} accessibilityLiveRegion="polite">
      <WaitingMosaic />
      <View style={styles.bottom} pointerEvents="box-none">
        <LinearGradient colors={[colors.scrimClear, colors.scrim]} style={styles.fade} />
        <View style={[styles.shade, { paddingBottom: insets.bottom + space.lg }]}>
          <GlassSurface radius={radius.lg} strength="regular" dark style={styles.panel}>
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
          </GlassSurface>
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg.media },
  bottom: { position: 'absolute', left: 0, right: 0, bottom: 0 },
  fade: { height: 48 },
  // White words keep their contrast over any picture (tokens.ts, `scrim`).
  shade: { backgroundColor: colors.scrim, paddingHorizontal: space.lg },
  panel: { alignSelf: 'stretch', gap: space.md, padding: space.lg },
  centered: { textAlign: 'center' },
});
