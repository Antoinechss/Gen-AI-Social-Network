import { type ComponentRef, useRef } from 'react';
import { Pressable, StyleSheet, TextInput, View } from 'react-native';

import { colors, fonts, fontSize, radius, space } from '@/theme';

import { Text } from './ui';

export const CODE_LENGTH = 6;

/**
 * Six boxes for a code, one field underneath: typing, a paste and the code iOS suggests from
 * the email all land in that one field, and the boxes only show it. Digits only.
 */
export function CodeBoxes({
  value,
  onChangeText,
  editable = true,
  invalid,
  autoFocus,
}: {
  value: string;
  onChangeText: (digits: string) => void;
  editable?: boolean;
  invalid?: boolean;
  autoFocus?: boolean;
}) {
  const input = useRef<ComponentRef<typeof TextInput>>(null);
  const digits = value.split('');
  return (
    <Pressable
      accessible={false}
      onPress={() => input.current?.focus()}
      style={styles.row}
      testID="code-boxes"
    >
      {Array.from({ length: CODE_LENGTH }, (_, i) => (
        <View
          key={i}
          importantForAccessibility="no-hide-descendants"
          accessibilityElementsHidden
          style={[
            styles.box,
            i === Math.min(digits.length, CODE_LENGTH - 1) && editable && styles.current,
            invalid && styles.invalid,
          ]}
        >
          <Text style={styles.digit}>{digits[i] ?? ''}</Text>
        </View>
      ))}
      <TextInput
        ref={input}
        testID="code-field"
        accessibilityLabel="Code"
        accessibilityHint="The 6 digits we emailed you"
        value={value}
        onChangeText={(text) => onChangeText(text.replace(/\D/g, '').slice(0, CODE_LENGTH))}
        editable={editable}
        autoFocus={autoFocus}
        keyboardType="number-pad"
        textContentType="oneTimeCode"
        autoComplete="one-time-code"
        maxLength={CODE_LENGTH}
        caretHidden
        style={styles.field}
      />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', justifyContent: 'center', gap: space.sm },
  box: {
    width: 48,
    height: 58,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: radius.md,
    backgroundColor: colors.fieldFill,
    borderWidth: 2,
    borderColor: colors.fieldFill,
  },
  current: { borderColor: colors.ink },
  invalid: { borderColor: colors.danger },
  digit: { fontFamily: fonts.extraBold, fontSize: fontSize.xxl, lineHeight: 30 },
  // The real field covers the boxes, invisible: a tap anywhere on them lands in it.
  field: { ...StyleSheet.absoluteFill, opacity: 0.02, color: 'transparent' },
});
