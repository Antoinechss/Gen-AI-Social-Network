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

export const GROW_MS = 300;
export const FADE_MS = 140;

/**
 * Over every screen, ignoring touches: the thumbnail that was tapped grows from where it was
 * to the whole screen while the post fades in under it, then it fades away. Goes with the
 * `fade` transition of the screens it opens.
 */
export function HeroOverlay() {
  const hero = useHero((s) => s.hero);
  const clear = useHero((s) => s.clear);
  return hero ? <Grow key={hero.key} hero={hero} onDone={clear} /> : null;
}

/** A picture growing from where `hero` says to the whole screen, then fading away. */
export function Grow({ hero, onDone }: { hero: Omit<Hero, 'key'>; onDone: () => void }) {
  const { width, height } = useWindowDimensions();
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
          if (done) runOnJS(onDone)();
        }),
      ),
    );
    // If the animation never reports back (the app was put away mid-way), don't stay over the screen.
    const giveUp = setTimeout(onDone, GROW_MS + 800);
    return () => clearTimeout(giveUp);
  }, [x, y, w, h, opacity, width, height, onDone]);

  const style = useAnimatedStyle(() => ({
    left: x.value,
    top: y.value,
    width: w.value,
    height: h.value,
    opacity: opacity.value,
  }));
  // The picture keeps the screen's size and is scaled to cover the box: a picture laid out again
  // at every step is drawn a frame late, and the box shows its black around it meanwhile.
  const cover = useAnimatedStyle(() => ({
    transform: [
      { translateX: (w.value - width) / 2 },
      { translateY: (h.value - height) / 2 },
      { scale: Math.max(w.value / width, h.value / height) },
    ],
  }));

  return (
    <Animated.View
      testID="hero"
      pointerEvents="none"
      style={[styles.box, style]}
      importantForAccessibility="no-hide-descendants"
      accessibilityElementsHidden
    >
      <Animated.View style={[styles.picture, { width, height }, cover]}>
        <Photo uri={hero.uri} style={StyleSheet.absoluteFill} />
      </Animated.View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  box: { position: 'absolute', overflow: 'hidden', backgroundColor: colors.bg.media },
  picture: { position: 'absolute', left: 0, top: 0 },
});
