import { useEffect, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  runOnJS,
  useAnimatedStyle,
  useSharedValue,
  withDelay,
  withSequence,
  withSpring,
  withTiming,
  type SharedValue,
} from 'react-native-reanimated';

import { useAgent } from '@/api/hooks/agents';
import { useRank } from '@/api/hooks/popularity';
import type { Post } from '@/api/types';
import { useEngagement } from '@/lib/engagement';
import { noteSeen } from '@/lib/seenScores';
import { tierOf } from '@/lib/tiers';
import { colors, fonts, radius, space } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

import { ScoreChip } from './Popularity';
import { Text } from './ui';

/** How long "+2" stays: long enough to read, short enough to stay a little treat. */
export const RISE_MS = 1800;
const RISE_STILL_MS = 2600;
const BURST_MS = 560;
const DOTS = 8;

/**
 * The score chip on the post on screen: the tier's colour, the score and the rank. It says
 * "+2" when the score went up since this phone last showed it, and gives a small burst when
 * the person likes, saves or comments on the post ("your like counts"). The number itself
 * never moves: the score is the server's, once an hour. Under Reduce Motion the "+2" only fades
 * in and out, and the burst is a brief light.
 */
export function FeedScoreChip({ post, active }: { post: Post; active: boolean }) {
  const handle = post.agent.handle;
  // Posts carry no score (AgentSummary): the profile has it, read for the post on screen only,
  // once per genial (and ready when its profile opens).
  const score = useAgent(handle, { enabled: active }).data?.popularity?.score;
  const rank = useRank(handle, { enabled: active && score !== undefined });
  const reduceMotion = usePrefersReducedMotion();
  // `active` is the post on screen, on a screen in focus: a comment sheet over it blurs it.
  const onScreen = active && score !== undefined;
  const [rise, setRise] = useState(0);
  const [burst, setBurst] = useState(0);

  useEffect(() => {
    if (!onScreen) return;
    let current = true;
    void noteSeen(handle, score).then((gained) => {
      if (current && gained > 0) setRise(gained);
    });
    return () => {
      current = false;
    };
  }, [onScreen, handle, score]);

  // A like, a save or a comment on this post since it was last on screen: one burst.
  useEffect(() => {
    if (!onScreen) return;
    const check = () => {
      if (useEngagement.getState().take(post.id)) setBurst((n) => n + 1);
    };
    check();
    return useEngagement.subscribe(check);
  }, [onScreen, post.id]);

  if (score === undefined) return null;
  const tier = tierOf(score).key;
  return (
    <View testID="feed-score">
      <Pop trigger={burst} still={reduceMotion}>
        <ScoreChip score={score} rank={rank} variant="media" />
      </Pop>
      {burst > 0 ? (
        <Burst key={burst} color={colors.tier[tier].arc[1]} still={reduceMotion} />
      ) : null}
      {rise > 0 ? <Rise points={rise} still={reduceMotion} onDone={() => setRise(0)} /> : null}
    </View>
  );
}

/** The chip grows a little and springs back at each burst. */
function Pop({
  trigger,
  still,
  children,
}: {
  trigger: number;
  still: boolean;
  children: React.ReactNode;
}) {
  const scale = useSharedValue(1);
  useEffect(() => {
    if (trigger === 0 || still) return;
    scale.value = withSequence(
      withTiming(1.14, { duration: 120, easing: Easing.out(Easing.quad) }),
      withSpring(1, { damping: 9, stiffness: 260 }),
    );
  }, [trigger, still, scale]);
  const style = useAnimatedStyle(() => ({ transform: [{ scale: scale.value }] }));
  return <Animated.View style={style}>{children}</Animated.View>;
}

/** Little dots of the tier's colour flying out of the chip; a still light under Reduce Motion. */
function Burst({ color, still }: { color: string; still: boolean }) {
  const progress = useSharedValue(0);
  useEffect(() => {
    progress.value = withTiming(1, { duration: still ? BURST_MS * 1.5 : BURST_MS });
  }, [progress, still]);
  const light = useAnimatedStyle(() => ({
    opacity: still ? Math.sin(progress.value * Math.PI) * 0.9 : 0,
  }));
  return (
    <View testID="score-burst" style={styles.burst} pointerEvents="none">
      {still ? (
        <Animated.View style={[styles.light, { boxShadow: `0 0 14px ${color}` }, light]} />
      ) : (
        Array.from({ length: DOTS }, (_, i) => (
          <Dot key={i} angle={(i / DOTS) * 2 * Math.PI} color={color} progress={progress} />
        ))
      )}
    </View>
  );
}

function Dot({
  angle,
  color,
  progress,
}: {
  angle: number;
  color: string;
  progress: SharedValue<number>;
}) {
  const style = useAnimatedStyle(() => {
    const out = 10 + progress.value * 18;
    return {
      opacity: 1 - progress.value,
      transform: [
        { translateX: Math.cos(angle) * out * 1.6 },
        { translateY: Math.sin(angle) * out },
        { scale: 1 - progress.value * 0.5 },
      ],
    };
  });
  return <Animated.View style={[styles.dot, { backgroundColor: color }, style]} />;
}

/** "+2" beside the chip, rising into place and fading; only fading under Reduce Motion. */
function Rise({ points, still, onDone }: { points: number; still: boolean; onDone: () => void }) {
  const opacity = useSharedValue(0);
  const lift = useSharedValue(still ? 0 : 10);
  useEffect(() => {
    const hold = still ? RISE_STILL_MS : RISE_MS - 500;
    opacity.value = withSequence(
      withTiming(1, { duration: 180 }),
      withDelay(
        hold,
        withTiming(0, { duration: 320 }, (finished) => {
          if (finished) runOnJS(onDone)();
        }),
      ),
    );
    if (!still) lift.value = withTiming(0, { duration: 520, easing: Easing.out(Easing.back(2)) });
  }, [opacity, lift, still, onDone]);
  const style = useAnimatedStyle(() => ({
    opacity: opacity.value,
    transform: [{ translateY: lift.value }],
  }));
  return (
    <Animated.View
      testID="score-rise"
      accessible
      accessibilityLabel={`Up ${points} since you last saw it`}
      accessibilityLiveRegion="polite"
      style={[styles.rise, style]}
      pointerEvents="none"
    >
      <Text variant="caption" style={styles.riseText}>
        +{points}
      </Text>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  burst: { ...StyleSheet.absoluteFill, alignItems: 'center', justifyContent: 'center' },
  dot: { position: 'absolute', width: 6, height: 6, borderRadius: 3 },
  light: { ...StyleSheet.absoluteFill, borderRadius: radius.sm },
  rise: {
    position: 'absolute',
    left: '100%',
    top: 0,
    marginLeft: space.sm,
    paddingHorizontal: space.sm,
    paddingVertical: space.xxs,
    borderRadius: radius.sm,
    backgroundColor: colors.popularity.up,
  },
  riseText: { color: colors.text.onMedia, fontFamily: fonts.bold },
});
