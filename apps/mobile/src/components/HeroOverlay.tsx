import { useEffect } from 'react';
import { StyleSheet, useWindowDimensions } from 'react-native';
import Animated, {
  Easing,
  runOnJS,
  useAnimatedStyle,
  useSharedValue,
  withDelay,
  withTiming,
} from 'react-native-reanimated';

import { useHero, type Hero } from '@/lib/hero';
import { colors } from '@/theme';

import { Photo } from './Photo';

const GROW_MS = 300;
const FADE_MS = 140;

/**
 * Over every screen, ignoring touches: the thumbnail that was tapped grows from where it was
 * to the whole screen while the post fades in under it, then it fades away. Goes with the
 * `fade` transition of the screens it opens.
 */
export function HeroOverlay() {
  const hero = useHero((s) => s.hero);
  return hero ? <Grow key={hero.key} hero={hero} /> : null;
}

function Grow({ hero }: { hero: Hero }) {
  const { width, height } = useWindowDimensions();
  const clear = useHero((s) => s.clear);
  const x = useSharedValue(hero.x);
  const y = useSharedValue(hero.y);
  const w = useSharedValue(hero.width);
  const h = useSharedValue(hero.height);
  const opacity = useSharedValue(1);

  useEffect(() => {
    const grow = { duration: GROW_MS, easing: Easing.out(Easing.cubic) };
    x.set(withTiming(0, grow));
    y.set(withTiming(0, grow));
    w.set(withTiming(width, grow));
    h.set(withTiming(height, grow));
    opacity.set(
      withDelay(
        GROW_MS - FADE_MS,
        withTiming(0, { duration: FADE_MS }, (done) => {
          if (done) runOnJS(clear)();
        }),
      ),
    );
    // If the animation never reports back (the app was put away mid-way), don't stay over the screen.
    const giveUp = setTimeout(clear, GROW_MS + 800);
    return () => clearTimeout(giveUp);
  }, [x, y, w, h, opacity, width, height, clear]);

  const style = useAnimatedStyle(() => ({
    left: x.value,
    top: y.value,
    width: w.value,
    height: h.value,
    opacity: opacity.value,
  }));

  return (
    <Animated.View
      testID="hero"
      pointerEvents="none"
      style={[styles.box, style]}
      importantForAccessibility="no-hide-descendants"
      accessibilityElementsHidden
    >
      <Photo uri={hero.uri} style={StyleSheet.absoluteFill} />
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  box: { position: 'absolute', overflow: 'hidden', backgroundColor: colors.bg.media },
});
