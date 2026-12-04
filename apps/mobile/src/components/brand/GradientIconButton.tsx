import { Pressable, StyleSheet, type PressableProps } from 'react-native';

import { colors, radius, touchTarget } from '@/theme';

import { Icon, type IconName } from '../icons/Icon';
import { GradientView } from './GradientView';

/** 44x44 soft-square gradient button with a white icon (e.g. the comment send button). */
export function GradientIconButton({
  icon,
  label,
  disabled,
  ...props
}: PressableProps & { icon: IconName; label: string }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: !!disabled }}
      disabled={disabled}
      {...props}
      style={({ pressed }) => [styles.button, (pressed || disabled) && styles.dimmed]}
    >
      <GradientView style={StyleSheet.absoluteFill} />
      <Icon name={icon} size={20} color={colors.text.onGradient} strokeWidth={2.5} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    width: touchTarget,
    height: touchTarget,
    borderRadius: radius.md,
    overflow: 'hidden',
    alignItems: 'center',
    justifyContent: 'center',
  },
  dimmed: { opacity: 0.5 },
});
