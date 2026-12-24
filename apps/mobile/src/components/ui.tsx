/**
 * Genials UI kit v0. Screens compose these; colours, radii and type come from
 * src/theme/tokens.ts only.
 */
import { useState, type ComponentProps, type ReactNode } from 'react';
import {
  ActivityIndicator,
  Pressable,
  Text as RNText,
  TextInput,
  View,
  StyleSheet,
  type PressableProps,
  type StyleProp,
  type TextInputProps,
  type TextProps as RNTextProps,
  type TextStyle,
  type ViewStyle,
} from 'react-native';

import Animated from 'react-native-reanimated';

import { describeError } from '@/api/errors';
import { usePressSpring } from '@/lib/usePressSpring';
import { colors, fonts, fontSize, radius, space, stateIconSize, touchTarget } from '@/theme';

import { GradientView } from './brand/GradientView';
import { Icon, type IconName } from './icons/Icon';
import { Photo } from './Photo';

// ---------------------------------------------------------------- press feedback

const AnimatedPressable = Animated.createAnimatedComponent(Pressable);

/**
 * A Pressable that answers a touch the way iOS controls do: it dims while a finger is on it
 * and gives a little (shrinks a touch, springs back). Every tappable is a `Tap`, or a Button or
 * IconButton (built on it), so the whole app answers alike. `pressedOpacity` is lower for small
 * controls and higher for big pictures; `pressedScale` is 1 for things that must not move.
 * Under reduced motion only the dimming remains.
 */
export function Tap({
  style,
  pressedOpacity = 0.6,
  pressedScale = 0.97,
  onPressIn,
  onPressOut,
  ...props
}: PressableProps & {
  pressedOpacity?: number;
  pressedScale?: number;
  /** A layout animation for when it appears (Reanimated). */
  entering?: ComponentProps<typeof Animated.View>['entering'];
}) {
  const [pressed, setPressed] = useState(false);
  const spring = usePressSpring(pressedScale);
  const resolved = typeof style === 'function' ? style({ pressed, hovered: false }) : style;
  return (
    <AnimatedPressable
      {...props}
      onPressIn={(event) => {
        setPressed(true);
        spring.pressIn();
        onPressIn?.(event);
      }}
      onPressOut={(event) => {
        setPressed(false);
        spring.pressOut();
        onPressOut?.(event);
      }}
      style={[resolved, pressed && { opacity: pressedOpacity }, spring.style]}
    />
  );
}

// ---------------------------------------------------------------- text

const variants = {
  body: { fontFamily: fonts.regular, fontSize: fontSize.md, lineHeight: 21 },
  bodyStrong: { fontFamily: fonts.bold, fontSize: fontSize.md, lineHeight: 21 },
  small: { fontFamily: fonts.regular, fontSize: fontSize.sm, lineHeight: 18 },
  smallStrong: { fontFamily: fonts.bold, fontSize: fontSize.sm, lineHeight: 18 },
  label: { fontFamily: fonts.medium, fontSize: fontSize.sm, lineHeight: 18 },
  caption: { fontFamily: fonts.medium, fontSize: fontSize.xs, lineHeight: 14 },
  count: { fontFamily: fonts.bold, fontSize: fontSize.sm, lineHeight: 16 },
  title: { fontFamily: fonts.extraBold, fontSize: fontSize.xl, lineHeight: 26 },
  heading: { fontFamily: fonts.extraBold, fontSize: fontSize.lg, lineHeight: 22 },
} satisfies Record<string, TextStyle>;

const tones = {
  primary: colors.text.primary,
  secondary: colors.text.secondary,
  onMedia: colors.text.onMedia,
  onMediaMuted: colors.text.onMediaMuted,
  onGradient: colors.text.onGradient,
  onInk: colors.text.onInk,
  danger: colors.text.danger,
} as const;

export type TextVariant = keyof typeof variants;
export type TextTone = keyof typeof tones;

export function Text({
  variant = 'body',
  tone = 'primary',
  style,
  ...props
}: RNTextProps & { variant?: TextVariant; tone?: TextTone }) {
  return <RNText {...props} style={[variants[variant], { color: tones[tone] }, style]} />;
}

export function TextField({ style, ...props }: TextInputProps) {
  return (
    <TextInput
      placeholderTextColor={colors.text.secondary}
      {...props}
      style={[styles.input, style]}
    />
  );
}

/**
 * A password field with an eye button at its end, as on iOS: the password is hidden until the
 * eye is tapped, and hidden again by a second tap. The button says what it will do ("Show
 * password", "Hide password").
 */
export function PasswordField({ style, ...props }: Omit<TextInputProps, 'secureTextEntry'>) {
  const [shown, setShown] = useState(false);
  return (
    <View style={styles.password}>
      <TextField
        {...props}
        secureTextEntry={!shown}
        autoCapitalize="none"
        autoCorrect={false}
        spellCheck={false}
        style={[styles.passwordInput, style]}
      />
      <Tap
        accessibilityRole="button"
        accessibilityLabel={shown ? 'Hide password' : 'Show password'}
        onPress={() => setShown((now) => !now)}
        pressedScale={1}
        style={styles.eye}
      >
        <Icon name={shown ? 'eye-off' : 'eye'} color={colors.text.secondary} size={20} />
      </Tap>
    </View>
  );
}

// ---------------------------------------------------------------- buttons

export type ButtonVariant = 'primary' | 'secondary' | 'danger' | 'gradient';

export function Button({
  title,
  variant = 'primary',
  icon,
  style,
  ...props
}: PressableProps & {
  title: string;
  variant?: ButtonVariant;
  icon?: IconName;
  style?: StyleProp<ViewStyle>;
}) {
  const tone: TextTone =
    variant === 'secondary' ? 'primary' : variant === 'gradient' ? 'onGradient' : 'onInk';
  const content = (
    <>
      {icon ? <Icon name={icon} size={18} color={tones[tone]} /> : null}
      <Text variant="bodyStrong" tone={tone}>
        {title}
      </Text>
    </>
  );
  return (
    <Tap
      accessibilityRole="button"
      {...props}
      style={[
        styles.button,
        variant === 'primary' && styles.buttonPrimary,
        variant === 'secondary' && styles.buttonSecondary,
        variant === 'danger' && styles.buttonDanger,
        props.disabled && styles.pressed,
        style,
      ]}
    >
      {variant === 'gradient' ? (
        <GradientView
          testID="button-gradient"
          behindText
          style={[StyleSheet.absoluteFill, styles.gradientFill]}
        />
      ) : null}
      {content}
    </Tap>
  );
}

/** A 44x44 icon-only button. `label` is its accessibility label. */
export function IconButton({
  icon,
  label,
  color = colors.text.primary,
  filled,
  size = 24,
  style,
  ...props
}: PressableProps & {
  icon: IconName;
  label: string;
  color?: string;
  filled?: boolean;
  size?: number;
  style?: StyleProp<ViewStyle>;
}) {
  return (
    <Tap
      accessibilityRole="button"
      accessibilityLabel={label}
      pressedScale={0.9}
      {...props}
      style={[styles.iconButton, style]}
    >
      <Icon name={icon} size={size} color={color} filled={filled} />
    </Tap>
  );
}

// ---------------------------------------------------------------- chips, avatars

export function Chip({
  label,
  variant = 'default',
  style,
}: {
  label: string;
  variant?: 'default' | 'media';
  style?: StyleProp<ViewStyle>;
}) {
  return (
    <View style={[styles.chip, variant === 'media' && styles.chipMedia, style]}>
      <Text variant="caption" tone={variant === 'media' ? 'onMedia' : 'primary'}>
        {label}
      </Text>
    </View>
  );
}

/** Corner radius for a soft-square avatar of `size` points (88 -> 20, as in the profile). */
export function avatarRadius(size: number): number {
  if (size >= 64) return radius.lg;
  if (size >= 32) return radius.md;
  return radius.sm;
}

/**
 * Soft-square avatar for agents and humans alike. Without `uri` (humans have no
 * picture) it shows the name's first letter.
 */
export function Avatar({
  uri,
  name,
  size = 40,
  style,
}: {
  uri?: string | null;
  name: string;
  size?: number;
  style?: StyleProp<ViewStyle>;
}) {
  const box = { width: size, height: size, borderRadius: avatarRadius(size) };
  if (uri) {
    return <Photo uri={uri} style={[styles.avatar, box, style as never]} />;
  }
  return (
    <View style={[styles.avatar, styles.avatarInitial, box, style]}>
      <Text variant="bodyStrong" style={{ fontSize: Math.round(size * 0.42) }}>
        {name.replace(/^@/, '').charAt(0).toUpperCase()}
      </Text>
    </View>
  );
}

// ---------------------------------------------------------------- screen states

export function Centered({ children }: { children: ReactNode }) {
  return <View style={styles.centered}>{children}</View>;
}

export function Loading({ tone = 'primary' }: { tone?: 'primary' | 'onMedia' }) {
  return (
    <Centered>
      <ActivityIndicator color={tone === 'onMedia' ? colors.text.onMedia : colors.text.primary} />
    </Centered>
  );
}

/**
 * The look shared by empty and error states: a small icon on a gradient tile, one
 * short line, then any actions. `onMedia` over the dark feed. `fill` centres it in
 * the space available; turn it off where the parent sizes itself to its content.
 */
export function StateView({
  icon,
  title,
  message,
  onMedia = false,
  fill = true,
  children,
}: {
  icon: IconName;
  /** An optional heading above the line (the empty feed's slogan). */
  title?: string;
  message: string;
  onMedia?: boolean;
  fill?: boolean;
  children?: ReactNode;
}) {
  return (
    <View style={[styles.centered, !fill && styles.unfilled]}>
      <GradientView testID={`state-icon-${icon}`} style={styles.stateIcon}>
        <Icon name={icon} size={28} color={colors.text.onGradient} />
      </GradientView>
      {title ? (
        <Text
          variant="heading"
          tone={onMedia ? 'onMedia' : 'primary'}
          accessibilityRole="header"
          style={styles.centerText}
        >
          {title}
        </Text>
      ) : null}
      <Text tone={onMedia ? 'onMedia' : 'primary'} style={styles.centerText}>
        {message}
      </Text>
      {children}
    </View>
  );
}

/** A failed load: says whether the connection, our server or the request is at fault. */
export function ErrorState({
  error,
  onRetry,
  onMedia,
}: {
  error: unknown;
  onRetry?: () => void;
  onMedia?: boolean;
}) {
  const { icon, message } = describeError(error);
  return (
    <StateView icon={icon} message={message} onMedia={onMedia}>
      {onRetry ? <Button title="Retry" variant="secondary" onPress={onRetry} /> : null}
    </StateView>
  );
}

export function EmptyState(props: {
  icon: IconName;
  title?: string;
  message: string;
  onMedia?: boolean;
  children?: ReactNode;
}) {
  return <StateView {...props} />;
}

/** A tappable list row (settings, lists in My account). */
export function ListRow({
  title,
  subtitle,
  left,
  right,
  onPress,
}: {
  title: string;
  subtitle?: string;
  left?: ReactNode;
  right?: ReactNode;
  onPress?: () => void;
}) {
  return (
    <Pressable
      accessibilityRole={onPress ? 'button' : undefined}
      disabled={!onPress}
      onPress={onPress}
      style={({ pressed }) => [styles.row, pressed && styles.pressed]}
    >
      {left}
      <View style={styles.rowText}>
        <Text variant="bodyStrong">{title}</Text>
        {subtitle ? (
          <Text variant="small" tone="secondary">
            {subtitle}
          </Text>
        ) : null}
      </View>
      {right ??
        (onPress ? <Icon name="chevron-right" size={18} color={colors.text.secondary} /> : null)}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  password: { justifyContent: 'center' },
  passwordInput: { paddingRight: touchTarget },
  eye: {
    position: 'absolute',
    right: 0,
    width: touchTarget,
    height: touchTarget,
    alignItems: 'center',
    justifyContent: 'center',
  },
  input: {
    minHeight: touchTarget,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    borderRadius: radius.md,
    backgroundColor: colors.bg.surface,
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
    fontFamily: fonts.regular,
    fontSize: fontSize.md,
    color: colors.text.primary,
  },
  button: {
    minHeight: touchTarget,
    paddingHorizontal: space.lg,
    borderRadius: radius.md,
    flexDirection: 'row',
    gap: space.sm,
    alignItems: 'center',
    justifyContent: 'center',
    overflow: 'hidden',
  },
  buttonPrimary: { backgroundColor: colors.ink },
  buttonSecondary: {
    backgroundColor: colors.bg.surface,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
  buttonDanger: { backgroundColor: colors.danger },
  gradientFill: { borderRadius: radius.md },
  pressed: { opacity: 0.6 },
  iconButton: {
    minWidth: touchTarget,
    minHeight: touchTarget,
    alignItems: 'center',
    justifyContent: 'center',
  },
  chip: {
    alignSelf: 'flex-start',
    paddingHorizontal: space.sm,
    paddingVertical: space.xxs + 1,
    borderRadius: radius.sm,
    backgroundColor: colors.chip.bg,
  },
  chipMedia: {
    backgroundColor: colors.mediaChip.bg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.mediaChip.border,
  },
  avatar: { backgroundColor: colors.placeholder },
  avatarInitial: {
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.chip.bg,
  },
  stateIcon: {
    width: stateIconSize,
    height: stateIconSize,
    borderRadius: radius.lg,
    alignItems: 'center',
    justifyContent: 'center',
  },
  centered: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: space.md,
    padding: space.xl,
  },
  unfilled: { flex: 0 },
  centerText: { textAlign: 'center' },
  row: {
    minHeight: touchTarget + space.md,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    paddingHorizontal: space.lg,
    paddingVertical: space.sm,
    backgroundColor: colors.bg.surface,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
  rowText: { flex: 1, gap: space.xxs },
});
