import { memo, useEffect } from 'react';
import { StyleSheet } from 'react-native';
import Animated, {
  Easing,
  useAnimatedProps,
  useAnimatedStyle,
  useSharedValue,
  type SharedValue,
  withDelay,
  withRepeat,
  withSequence,
  withTiming,
} from 'react-native-reanimated';
import Svg, { Circle } from 'react-native-svg';

import type { View } from '@/lib/map/globe';
import { colors } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

export const STARS = 210;
/** One in this many twinkles, slowly. */
export const TWINKLE_EVERY = 14;
/** The nearest layer moves this far across the whole turn of the globe (pixels). */
const SWAY = [5, 12, 24];
const MARGIN = Math.max(...SWAY) + 2;

interface Star {
  x: number;
  y: number;
  r: number;
  opacity: number;
  twinkle: boolean;
}

/** The same sky every time: numbers from a fixed seed. Far stars are small and dim. */
function sky(): Star[][] {
  let seed = 7;
  const next = () => {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647;
  };
  const layers: Star[][] = [[], [], []];
  for (let i = 0; i < STARS; i++) {
    const depth = next() < 0.55 ? 0 : next() < 0.7 ? 1 : 2;
    layers[depth]?.push({
      x: next(),
      y: next(),
      r: 0.35 + depth * 0.25 + next() * next() * (0.7 + depth * 0.5),
      opacity: 0.2 + depth * 0.12 + next() * 0.5,
      twinkle: i % TWINKLE_EVERY === 0,
    });
  }
  return layers;
}

const SKY = sky();

const AnimatedCircle = Animated.createAnimatedComponent(Circle);

function Twinkle({
  x,
  y,
  r,
  opacity,
  index,
}: {
  x: number;
  y: number;
  r: number;
  opacity: number;
  index: number;
}) {
  const reduceMotion = usePrefersReducedMotion();
  const dim = useSharedValue(1);
  useEffect(() => {
    if (reduceMotion) return;
    const slow = 1800 + (index % 5) * 500;
    dim.set(
      withDelay(
        (index % 7) * 420,
        withRepeat(
          withSequence(
            withTiming(0.2, { duration: slow, easing: Easing.inOut(Easing.sin) }),
            withTiming(1, { duration: slow, easing: Easing.inOut(Easing.sin) }),
          ),
          -1,
        ),
      ),
    );
  }, [dim, index, reduceMotion]);
  const props = useAnimatedProps(() => ({ opacity: opacity * dim.get() }));
  return <AnimatedCircle cx={x} cy={y} r={r} fill={colors.globe.star} animatedProps={props} />;
}

const Layer = memo(function Layer({
  stars,
  width,
  height,
  moveX,
  moveY,
  depth,
}: {
  stars: Star[];
  width: number;
  height: number;
  /** Moved from outside, so that turning the globe doesn't redraw the stars. */
  moveX: SharedValue<number>;
  moveY: SharedValue<number>;
  depth: number;
}) {
  const reduceMotion = usePrefersReducedMotion();
  const style = useAnimatedStyle(() => ({
    transform: [{ translateX: moveX.get() }, { translateY: moveY.get() }],
  }));
  const w = width + 2 * MARGIN;
  const h = height + 2 * MARGIN;
  return (
    <Animated.View
      pointerEvents="none"
      style={[styles.layer, { left: -MARGIN, top: -MARGIN, width: w, height: h }, style]}
    >
      <Svg width={w} height={h} accessible={false}>
        {stars.map((star, i) => {
          const x = MARGIN + star.x * width;
          const y = MARGIN + star.y * height;
          return star.twinkle && !reduceMotion ? (
            <Twinkle key={i} x={x} y={y} r={star.r} opacity={star.opacity} index={i + depth} />
          ) : (
            <Circle
              key={i}
              cx={x}
              cy={y}
              r={star.r}
              fill={colors.globe.star}
              opacity={star.opacity}
            />
          );
        })}
      </Svg>
    </Animated.View>
  );
});

/**
 * The sky: three layers of stars, a few twinkling, that sway a little as the globe
 * turns (the nearer, the more). Reduced motion keeps the stars still and steady.
 */
export function Starfield({ width, height, view }: { width: number; height: number; view: View }) {
  const reduceMotion = usePrefersReducedMotion();
  const x0 = useSharedValue(0);
  const x1 = useSharedValue(0);
  const x2 = useSharedValue(0);
  const y0 = useSharedValue(0);
  const y1 = useSharedValue(0);
  const y2 = useSharedValue(0);
  const moves = [
    [x0, y0],
    [x1, y1],
    [x2, y2],
  ] as const;
  const east = Math.sin((view.longitude * Math.PI) / 180);
  const north = view.latitude / 75;
  useEffect(() => {
    moves.forEach(([x, y], depth) => {
      const sway = reduceMotion ? 0 : (SWAY[depth] ?? 0);
      x.set(-east * sway);
      y.set(north * sway);
    });
    // The values are stable; the sway follows the view.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [east, north, reduceMotion]);
  return (
    <>
      {SKY.map((stars, depth) => (
        <Layer
          key={depth}
          stars={stars}
          width={width}
          height={height}
          depth={depth}
          moveX={moves[depth]?.[0] ?? x0}
          moveY={moves[depth]?.[1] ?? y0}
        />
      ))}
    </>
  );
}

const styles = StyleSheet.create({
  layer: { position: 'absolute' },
});
