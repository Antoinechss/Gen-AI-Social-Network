import { useEffect } from 'react';
import { ActivityIndicator, StyleSheet, View } from 'react-native';
import Animated, {
  cancelAnimation,
  Easing,
  useAnimatedStyle,
  useSharedValue,
  withRepeat,
  withTiming,
} from 'react-native-reanimated';

import type { Spawn } from '@/api/types';
import { Icon } from '@/components/icons/Icon';
import { Photo } from '@/components/Photo';
import { Button, Text } from '@/components/ui';
import { STEP_TEXT } from '@/lib/spawn/problems';
import { colors, space } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

import { Stage } from './Stage';

/** How far and how slowly the look comes closer while they wait. */
const CLOSER = 1.08;
const CLOSER_MS = 12_000;

/**
 * The wait of a `clip` spawn once its look is picked (ADR 0051): the look itself, full screen,
 * and one short line. While the clip is made, and again while the genial is set up.
 */
export function ClipWaiting({
  spawn,
  lookUri,
  trouble,
  onRetry,
}: {
  spawn: Spawn;
  /** The picked look, if there is a picture of it to show. */
  lookUri: string | null;
  /** The last read of the spawn failed: what to say. */
  trouble?: string | null;
  onRetry?: () => void;
}) {
  const setting = spawn.status === 'spawning';
  // The clip's own step goes without saying; a queue or a pause does not.
  const step = spawn.step && spawn.step !== 'making_voices' ? STEP_TEXT[spawn.step] : null;
  return (
    <Stage media={<Look uri={lookUri} name={spawn.name} />}>
      <View accessibilityLiveRegion="polite" style={styles.text}>
        <ActivityIndicator color={colors.text.onMedia} />
        <Text variant="title" tone="onMedia" style={styles.centered} accessibilityRole="header">
          {setting ? `Setting up ${spawn.name}…` : `Giving ${spawn.name} a voice…`}
        </Text>
        {step ? (
          <Text tone="onMediaMuted" style={styles.centered}>
            {step}
          </Text>
        ) : null}
        <Text variant="small" tone="onMediaMuted" style={styles.centered}>
          You can leave and come back.
        </Text>
      </View>
      {trouble ? (
        <>
          <Text tone="onMedia" style={styles.centered} accessibilityRole="alert">
            {trouble}
          </Text>
          {onRetry ? <Button title="Retry" variant="secondary" onPress={onRetry} /> : null}
        </>
      ) : null}
    </Stage>
  );
}

/** The look, slowly coming closer; still under reduced motion. */
function Look({ uri, name }: { uri: string | null; name: string }) {
  const reduceMotion = usePrefersReducedMotion();
  const scale = useSharedValue(1);
  useEffect(() => {
    if (reduceMotion) return;
    scale.set(
      withRepeat(
        withTiming(CLOSER, { duration: CLOSER_MS, easing: Easing.inOut(Easing.ease) }),
        -1,
        true,
      ),
    );
    return () => cancelAnimation(scale);
  }, [reduceMotion, scale]);
  const animated = useAnimatedStyle(() => ({ transform: [{ scale: scale.value }] }));
  if (!uri) {
    return (
      <View style={[StyleSheet.absoluteFill, styles.none]}>
        <Icon name="genial" size={64} color={colors.text.onMedia} />
      </View>
    );
  }
  return (
    <Animated.View testID="stage-look-motion" style={[StyleSheet.absoluteFill, animated]}>
      <Photo
        testID="stage-look"
        accessible
        accessibilityRole="image"
        accessibilityLabel={`${name}’s look`}
        uri={uri}
        private
        style={StyleSheet.absoluteFill}
      />
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  text: { alignItems: 'center', gap: space.sm },
  centered: { textAlign: 'center' },
  // Above the words, which take the lower part.
  none: { alignItems: 'center', justifyContent: 'center', paddingBottom: '40%' },
});
