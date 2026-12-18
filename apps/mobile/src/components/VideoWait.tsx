import { ActivityIndicator, StyleSheet, View } from 'react-native';

import { colors, space } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

import { GlassButton, GlassSurface } from './Glass';
import { Text } from './ui';

/** A small chip in the middle of a video that is slow to start. Still words with Reduce Motion. */
export function VideoLoader() {
  const reduceMotion = usePrefersReducedMotion();
  return (
    <View
      testID="video-loader"
      accessible
      accessibilityLabel="Loading video"
      accessibilityLiveRegion="polite"
      pointerEvents="none"
      style={styles.middle}
    >
      <GlassSurface radius={20} style={styles.chip}>
        {reduceMotion ? (
          <Text variant="caption" tone="onMedia">
            Loading…
          </Text>
        ) : (
          <ActivityIndicator color={colors.text.onMedia} />
        )}
      </GlassSurface>
    </View>
  );
}

/** The video did not start in time: ask for it again. */
export function VideoRetry({ onPress }: { onPress: () => void }) {
  return (
    <View style={styles.middle} pointerEvents="box-none">
      <GlassButton testID="video-retry" icon="play-solid" title="Retry" onPress={onPress} />
    </View>
  );
}

const styles = StyleSheet.create({
  middle: {
    ...StyleSheet.absoluteFill,
    alignItems: 'center',
    justifyContent: 'center',
  },
  chip: { minWidth: 40, minHeight: 40, paddingHorizontal: space.md },
});
