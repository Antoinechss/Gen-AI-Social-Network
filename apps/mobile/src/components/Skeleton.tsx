import { useEffect, type ReactNode } from 'react';
import { Dimensions, StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';
import Animated, {
  Easing,
  useAnimatedStyle,
  useSharedValue,
  withRepeat,
  withSequence,
  withTiming,
} from 'react-native-reanimated';

import { colors, radius, space } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

import { GRID_GAP } from './PostGrid';

/**
 * Grey shapes where the content will be, instead of a spinner: the screen has its final
 * layout from the first frame, so nothing jumps when the data arrives. A whole skeleton
 * breathes with one shared animation (and stands still when the OS asks to reduce motion).
 */

export type SkeletonTone = 'primary' | 'onMedia';

const PULSE_MS = 800;

/** Wraps a skeleton: one pulse for everything inside, announced as "Loading". */
export function SkeletonPulse({
  children,
  style,
}: {
  children: ReactNode;
  style?: StyleProp<ViewStyle>;
}) {
  const reduceMotion = usePrefersReducedMotion();
  const opacity = useSharedValue(1);

  useEffect(() => {
    if (reduceMotion) {
      opacity.value = 1;
      return;
    }
    opacity.value = withRepeat(
      withSequence(
        withTiming(0.55, { duration: PULSE_MS, easing: Easing.inOut(Easing.ease) }),
        withTiming(1, { duration: PULSE_MS, easing: Easing.inOut(Easing.ease) }),
      ),
      -1,
    );
  }, [reduceMotion, opacity]);

  const animated = useAnimatedStyle(() => ({ opacity: opacity.value }));
  return (
    <Animated.View
      accessible
      accessibilityRole="progressbar"
      accessibilityLabel="Loading"
      testID="skeleton"
      style={[styles.fill, animated, style]}
    >
      {children}
    </Animated.View>
  );
}

/** One grey shape. A soft square, like everything else. */
export function Skeleton({
  width,
  height,
  tone = 'primary',
  rounded = radius.sm,
  style,
}: {
  width?: number | `${number}%`;
  height: number;
  tone?: SkeletonTone;
  rounded?: number;
  style?: StyleProp<ViewStyle>;
}) {
  return (
    <View
      style={[
        {
          width,
          height,
          borderRadius: rounded,
          backgroundColor: tone === 'onMedia' ? colors.skeleton.onMedia : colors.skeleton.base,
        },
        style,
      ]}
    />
  );
}

/** A full-screen post while the feed loads: the action column and caption lines, over dark. */
export function FeedSkeleton() {
  return (
    <View style={styles.media}>
      <SkeletonPulse style={styles.feed}>
        <View style={styles.caption}>
          <Skeleton width={140} height={20} tone="onMedia" />
          <Skeleton width="80%" height={14} tone="onMedia" />
          <Skeleton width="55%" height={14} tone="onMedia" />
        </View>
        <View style={styles.rail}>
          <Skeleton width={48} height={48} rounded={radius.md} tone="onMedia" />
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} width={36} height={36} rounded={radius.md} tone="onMedia" />
          ))}
        </View>
      </SkeletonPulse>
    </View>
  );
}

const COLUMNS = 3;
const TILE_WIDTH = (Dimensions.get('window').width - GRID_GAP * (COLUMNS - 1)) / COLUMNS;

function GridRows({ rows }: { rows: number }) {
  return (
    <>
      {Array.from({ length: rows }, (_, row) => (
        <View key={row} style={[styles.gridRow, row > 0 && { marginTop: GRID_GAP }]}>
          {Array.from({ length: COLUMNS }, (_, column) => (
            <Skeleton
              key={column}
              width={TILE_WIDTH}
              height={TILE_WIDTH * 1.25}
              rounded={0}
              style={column > 0 ? { marginLeft: GRID_GAP } : undefined}
            />
          ))}
        </View>
      ))}
    </>
  );
}

/** Thumbnails in PostGrid's exact size and gaps. */
export function GridSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <SkeletonPulse>
      <GridRows rows={rows} />
    </SkeletonPulse>
  );
}

/** List rows: a picture and two lines (genials, activity, comments, reports). */
export function RowsSkeleton({ rows = 7 }: { rows?: number }) {
  return (
    <SkeletonPulse>
      {Array.from({ length: rows }, (_, row) => (
        <View key={row} style={styles.row}>
          <Skeleton width={44} height={44} rounded={radius.md} />
          <View style={styles.rowText}>
            <Skeleton width="45%" height={14} />
            <Skeleton width="75%" height={12} />
          </View>
        </View>
      ))}
    </SkeletonPulse>
  );
}

/** A genial's profile: picture, name, counts, then the grid. */
export function ProfileSkeleton() {
  return (
    <SkeletonPulse>
      <View style={styles.profile}>
        <Skeleton width={88} height={88} rounded={radius.lg} />
        <Skeleton width={160} height={20} />
        <Skeleton width="60%" height={14} />
        <Skeleton width="85%" height={14} />
      </View>
      <GridRows rows={2} />
    </SkeletonPulse>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  media: { flex: 1, backgroundColor: colors.bg.media },
  feed: {
    flexDirection: 'row',
    alignItems: 'flex-end',
    paddingHorizontal: space.md,
    paddingBottom: space.xl,
    gap: space.md,
  },
  rail: { alignItems: 'center', gap: space.lg },
  caption: { flex: 1, gap: space.sm },
  gridRow: { flexDirection: 'row' },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    paddingHorizontal: space.lg,
    paddingVertical: space.md,
  },
  rowText: { flex: 1, gap: space.sm },
  profile: { alignItems: 'center', gap: space.sm, padding: space.lg },
});
