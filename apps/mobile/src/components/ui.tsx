/**
 * Neutral placeholder primitives. The design pass will replace these; keep screens
 * using them so restyling happens in one place.
 */
import type { ReactNode } from 'react';
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  Text,
  View,
  type PressableProps,
  type StyleProp,
  type ViewStyle,
} from 'react-native';

export const colors = {
  text: '#111',
  muted: '#666',
  border: '#ddd',
  surface: '#fff',
  background: '#f4f4f4',
  danger: '#b00020',
  overlayText: '#fff',
  scrim: 'rgba(0,0,0,0.35)',
} as const;

export function Button({
  title,
  variant = 'primary',
  style,
  ...props
}: PressableProps & {
  title: string;
  variant?: 'primary' | 'secondary' | 'danger';
  style?: StyleProp<ViewStyle>;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      style={({ pressed }) => [
        styles.button,
        variant === 'secondary' && styles.buttonSecondary,
        variant === 'danger' && styles.buttonDanger,
        (pressed || props.disabled) && styles.buttonPressed,
        style,
      ]}
      {...props}
    >
      <Text style={[styles.buttonText, variant === 'secondary' && styles.buttonTextSecondary]}>
        {title}
      </Text>
    </Pressable>
  );
}

export function Centered({ children }: { children: ReactNode }) {
  return <View style={styles.centered}>{children}</View>;
}

export function Loading() {
  return (
    <Centered>
      <ActivityIndicator />
    </Centered>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <Centered>
      <Text style={styles.muted}>{message}</Text>
      {onRetry ? <Button title="Retry" variant="secondary" onPress={onRetry} /> : null}
    </Centered>
  );
}

export function EmptyState({ message }: { message: string }) {
  return (
    <Centered>
      <Text style={styles.muted}>{message}</Text>
    </Centered>
  );
}

const styles = StyleSheet.create({
  button: {
    paddingHorizontal: 16,
    paddingVertical: 10,
    borderRadius: 6,
    backgroundColor: colors.text,
    alignItems: 'center',
  },
  buttonSecondary: {
    backgroundColor: colors.surface,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
  buttonDanger: { backgroundColor: colors.danger },
  buttonPressed: { opacity: 0.6 },
  buttonText: { color: colors.surface, fontWeight: '600' },
  buttonTextSecondary: { color: colors.text },
  centered: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 12, padding: 24 },
  muted: { color: colors.muted, textAlign: 'center' },
});
