import { useEffect, useState, type ReactNode } from 'react';
import {
  AccessibilityInfo,
  Platform,
  StyleSheet,
  View,
  type PressableProps,
  type StyleProp,
  type ViewStyle,
} from 'react-native';
import { BlurView } from 'expo-blur';
import { GlassView, isGlassEffectAPIAvailable, isLiquidGlassAvailable } from 'expo-glass-effect';

import { colors, space } from '@/theme';
import { mediaShadow } from '@/theme/shadows';

import { Icon, type IconName } from './icons/Icon';
import { Text, Tap } from './ui';

/**
 * Buttons over a video or a picture, made of clear frosted glass: the picture shows through,
 * blurred, lightened by no more than 20% white, with a thin bright edge, strongest at the top.
 * No colour, no gradient, no gloss. The icon and the words are white with a soft dark shadow, so
 * they read on a white T-shirt as well as on a night street.
 *
 * What the surface is, in order: a plain light button with a dark icon when Reduce Transparency
 * is on; the system's own glass on an iPhone that has it; a blur on other iPhones; a plain
 * translucent fill on Android, and for any button past the third on a screen (blurs are costly).
 *
 * Never put an opacity under 1 on the glass or on what holds it (it can stop drawing): the
 * button's own press feedback is a small scale and a lighter fill, and `Tap` is told not to dim.
 */
const MAX_BLURS = 3;
const BLUR_INTENSITY = 40;
const PANEL_BLUR_INTENSITY = 70;

let blursInUse = 0;

/** Whether this surface may use the system's glass or a blur: three at most are on screen. */
function useBlurSlot(wanted: boolean): boolean {
  const [granted, setGranted] = useState(false);
  useEffect(() => {
    if (!wanted || blursInUse >= MAX_BLURS) return;
    blursInUse += 1;
    // The count lives outside React (a screen-wide limit): this takes a place in it.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setGranted(true);
    return () => {
      blursInUse -= 1;
      setGranted(false);
    };
  }, [wanted]);
  return wanted && granted;
}

/** The system's Reduce Transparency setting, kept up to date. */
export function useReduceTransparency(): boolean {
  const [on, setOn] = useState(false);
  useEffect(() => {
    let live = true;
    void AccessibilityInfo.isReduceTransparencyEnabled().then((value) => {
      if (live) setOn(value);
    });
    const subscription = AccessibilityInfo.addEventListener('reduceTransparencyChanged', setOn);
    return () => {
      live = false;
      subscription.remove();
    };
  }, []);
  return on;
}

export type GlassKind = 'glass' | 'blur' | 'flat' | 'solid';

/** The system's glass can be drawn: iOS 26 and the API is there (some betas lack it). */
function systemGlass(): boolean {
  return Platform.OS === 'ios' && isLiquidGlassAvailable() && isGlassEffectAPIAvailable();
}

/** Which surface a button gets now. */
export function useGlassKind(): GlassKind {
  const solid = useReduceTransparency();
  const wantsBlur = !solid && Platform.OS === 'ios';
  const slot = useBlurSlot(wantsBlur);
  if (solid) return 'solid';
  if (!slot) return 'flat';
  return systemGlass() ? 'glass' : 'blur';
}

/**
 * The glass itself, filling a box of the given radius. `visible` false turns the system's glass
 * off (its style becomes "none") instead of fading the box.
 */
export function GlassSurface({
  radius,
  visible = true,
  pressed = false,
  strength = 'clear',
  dark = false,
  style,
  children,
}: {
  radius: number;
  visible?: boolean;
  pressed?: boolean;
  /** `regular` is the frosted glass of a panel with words on it (dark over the globe); `clear` is for buttons. */
  strength?: 'clear' | 'regular';
  /** Keeps the system's glass dark whatever is behind it, for white words over bright pictures. */
  dark?: boolean;
  style?: StyleProp<ViewStyle>;
  children?: ReactNode;
}) {
  const kind = useGlassKind();
  const shape = { borderRadius: radius };
  const edge = (
    <View
      pointerEvents="none"
      testID="glass-edge"
      style={[StyleSheet.absoluteFill, styles.edge, shape]}
    />
  );
  const press = pressed ? (
    <View pointerEvents="none" style={[StyleSheet.absoluteFill, styles.pressed, shape]} />
  ) : null;

  if (kind === 'glass') {
    return (
      <GlassView
        testID="glass-surface"
        glassEffectStyle={visible ? strength : 'none'}
        isInteractive
        colorScheme={dark ? 'dark' : undefined}
        style={[styles.surface, shape, style]}
      >
        {edge}
        {children}
      </GlassView>
    );
  }
  if (kind === 'blur') {
    return (
      <View testID="blur-surface" style={[styles.surface, shape, styles.clip, style]}>
        {visible ? (
          <BlurView
            intensity={strength === 'regular' ? PANEL_BLUR_INTENSITY : BLUR_INTENSITY}
            tint={strength === 'regular' ? 'dark' : undefined}
            style={StyleSheet.absoluteFill}
          />
        ) : null}
        {strength === 'regular' ? null : (
          <View pointerEvents="none" style={[StyleSheet.absoluteFill, styles.lighten]} />
        )}
        {press}
        {edge}
        {children}
      </View>
    );
  }
  if (kind === 'solid') {
    return (
      <View testID="solid-surface" style={[styles.surface, shape, styles.solid, style]}>
        {children}
      </View>
    );
  }
  return (
    <View
      testID="flat-surface"
      style={[styles.surface, shape, strength === 'regular' ? styles.dim : styles.lighten, style]}
    >
      {press}
      {edge}
      {children}
    </View>
  );
}

const CIRCLE = 44;

/**
 * An icon button (a circle) or, with `title`, a pill. Used over every video and picture.
 * `accessibilityLabel` is what a screen reader says (the title, when there is one).
 */
export function GlassButton({
  icon,
  title,
  accessibilityLabel,
  size = CIRCLE,
  iconSize = 22,
  fill = false,
  dimmed = false,
  style,
  onPressIn,
  onPressOut,
  ...props
}: Omit<PressableProps, 'style' | 'children'> & {
  icon?: IconName;
  title?: string;
  accessibilityLabel?: string;
  /** The circle's width and height, and the pill's height. */
  size?: number;
  iconSize?: number;
  /** A pill as wide as its box (in a row of buttons). */
  fill?: boolean;
  /** Icon and words faded, for a button that can't be pressed now. The glass itself never is. */
  dimmed?: boolean;
  style?: StyleProp<ViewStyle>;
}) {
  const [pressed, setPressed] = useState(false);
  const solid = useReduceTransparency();
  const tint = solid ? colors.text.primary : colors.text.onMedia;
  const pill = title !== undefined;
  return (
    <Tap
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? title}
      // Glass must not sit under a reduced opacity: the press is a scale and a lighter fill.
      pressedOpacity={1}
      pressedScale={0.94}
      hitSlop={Math.max(0, (CIRCLE - size) / 2)}
      {...props}
      onPressIn={(event) => {
        setPressed(true);
        onPressIn?.(event);
      }}
      onPressOut={(event) => {
        setPressed(false);
        onPressOut?.(event);
      }}
      style={[pill ? undefined : { width: size, height: size }, style]}
    >
      <GlassSurface
        radius={size / 2}
        pressed={pressed}
        style={[
          { height: size },
          pill ? { paddingHorizontal: space.lg } : { width: size },
          fill && styles.fill,
          styles.content,
        ]}
      >
        {icon ? (
          <View style={[solid ? undefined : mediaShadow.glassIcon, dimmed && styles.dimmed]}>
            <Icon name={icon} size={iconSize} color={tint} />
          </View>
        ) : null}
        {pill ? (
          <Text
            variant="bodyStrong"
            style={[
              { color: tint },
              solid ? undefined : mediaShadow.glassText,
              dimmed && styles.dimmed,
            ]}
          >
            {title}
          </Text>
        ) : null}
      </GlassSurface>
    </Tap>
  );
}

const styles = StyleSheet.create({
  surface: { alignItems: 'center', justifyContent: 'center' },
  content: { flexDirection: 'row', gap: space.sm },
  fill: { alignSelf: 'stretch' },
  dimmed: { opacity: 0.5 },
  clip: { overflow: 'hidden' },
  lighten: { backgroundColor: colors.glass.lighten },
  solid: { backgroundColor: colors.glass.solid },
  dim: { backgroundColor: colors.scrim },
  pressed: { backgroundColor: colors.glass.pressed },
  edge: {
    borderWidth: StyleSheet.hairlineWidth * 2,
    borderColor: colors.glass.edge,
    borderTopColor: colors.glass.edgeTop,
  },
});
