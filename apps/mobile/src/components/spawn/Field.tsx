import type { ReactNode } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { Icon } from '@/components/icons/Icon';
import { Tap, Text } from '@/components/ui';
import { colors, radius, space, touchTarget } from '@/theme';

/** A labelled block of the form, with optional helper text under it. */
export function Field({
  label,
  hint,
  counter,
  fresh,
  children,
}: {
  label: string;
  hint?: string;
  /** For instance "12/400". */
  counter?: string;
  /** The voice filled this in: highlighted until it is kept, changed or put back. */
  fresh?: { onKeep: () => void; onUndo?: () => void };
  children: ReactNode;
}) {
  return (
    <View
      style={[styles.field, fresh && styles.fresh]}
      testID={fresh ? `fresh-${label}` : undefined}
    >
      <Text variant="bodyStrong" accessibilityRole="header">
        {label}
      </Text>
      {children}
      {hint || counter ? (
        <View style={styles.under}>
          {hint ? (
            <Text variant="small" tone="secondary" style={styles.hint}>
              {hint}
            </Text>
          ) : null}
          {counter ? (
            <Text
              variant="caption"
              tone="secondary"
              accessibilityLabel={`${label}: ${counter} characters`}
            >
              {counter}
            </Text>
          ) : null}
        </View>
      ) : null}
      {fresh ? (
        <View style={styles.review}>
          <Text variant="small" style={styles.hint}>
            From your recording
          </Text>
          {fresh.onUndo ? (
            <Tap
              accessibilityRole="button"
              accessibilityLabel={`Undo ${label}`}
              onPress={fresh.onUndo}
              style={styles.action}
            >
              <Text variant="label">Undo</Text>
            </Tap>
          ) : null}
          <Tap
            accessibilityRole="button"
            accessibilityLabel={`Keep ${label}`}
            onPress={fresh.onKeep}
            style={styles.action}
          >
            <Text variant="smallStrong">Keep</Text>
          </Tap>
        </View>
      ) : null}
    </View>
  );
}

export function Checkbox({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <Pressable
      accessibilityRole="checkbox"
      accessibilityLabel={label}
      accessibilityState={{ checked }}
      onPress={() => onChange(!checked)}
      style={({ pressed }) => [styles.checkRow, pressed && styles.pressed]}
    >
      <View style={[styles.box, checked && styles.boxChecked]}>
        {checked ? <Icon name="check" size={16} color={colors.text.onInk} /> : null}
      </View>
      <Text style={styles.checkText}>{label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  field: { gap: space.sm },
  fresh: {
    padding: space.md,
    borderRadius: radius.md,
    borderWidth: 1.5,
    borderColor: colors.highlight.edge,
    backgroundColor: colors.highlight.bg,
  },
  review: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  action: {
    minHeight: touchTarget,
    minWidth: touchTarget,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: space.sm,
  },
  under: { flexDirection: 'row', gap: space.md, justifyContent: 'space-between' },
  hint: { flex: 1 },
  pressed: { opacity: 0.6 },
  checkRow: { minHeight: touchTarget, flexDirection: 'row', alignItems: 'center', gap: space.md },
  box: {
    width: 26,
    height: 26,
    borderRadius: radius.sm,
    borderWidth: 1.5,
    borderColor: colors.ink,
    alignItems: 'center',
    justifyContent: 'center',
  },
  boxChecked: { backgroundColor: colors.ink },
  checkText: { flex: 1 },
});
