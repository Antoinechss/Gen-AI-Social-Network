import { ActivityIndicator, StyleSheet, View } from 'react-native';

import { colors, radius, space, touchTarget } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

import { Icon } from './icons/Icon';
import { Text, Tap } from './ui';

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
      <View style={styles.chip}>
        {reduceMotion ? (
          <Text variant="caption" tone="onMedia">
            Loading…
          </Text>
        ) : (
          <ActivityIndicator color={colors.text.onMedia} />
        )}
      </View>
    </View>
  );
}

/** The video did not start in time: ask for it again. */
export function VideoRetry({ onPress }: { onPress: () => void }) {
  return (
    <View style={styles.middle} pointerEvents="box-none">
      <Tap
        testID="video-retry"
        accessibilityRole="button"
        accessibilityLabel="Retry"
        onPress={onPress}
        style={styles.retry}
      >
        <Icon name="play-solid" size={20} color={colors.text.onMedia} />
        <Text variant="bodyStrong" tone="onMedia">
          Retry
        </Text>
      </Tap>
    </View>
  );
}

const styles = StyleSheet.create({
  middle: {
    ...StyleSheet.absoluteFill,
    alignItems: 'center',
    justifyContent: 'center',
  },
  chip: {
    minWidth: 40,
    minHeight: 40,
    paddingHorizontal: space.md,
    borderRadius: radius.md,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.mediaChip.bg,
  },
  retry: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    minHeight: touchTarget,
    paddingHorizontal: space.lg,
    borderRadius: radius.md,
    backgroundColor: colors.mediaChip.bg,
  },
});
