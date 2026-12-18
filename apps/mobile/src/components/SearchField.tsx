import { type ComponentRef, forwardRef, useImperativeHandle, useRef, useState } from 'react';
import { StyleSheet, TextInput, View } from 'react-native';

import { colors, fonts, fontSize, radius, space } from '@/theme';

import { Icon } from './icons/Icon';
import { IconButton, Tap, Text } from './ui';

export interface SearchFieldHandle {
  blur: () => void;
}

/**
 * A search field that is always there: full width, tall, rounded, with a magnifier and a
 * clear button, like the system's search bar. It is part of the page, not of the header, so
 * it never collapses when the page scrolls. While it has the keyboard a Cancel button
 * empties it and puts the keyboard away.
 */
export const SearchField = forwardRef<
  SearchFieldHandle,
  {
    value: string;
    onChangeText: (text: string) => void;
    onFocusChange?: (focused: boolean) => void;
    placeholder?: string;
    autoFocus?: boolean;
  }
>(function SearchField(
  { value, onChangeText, onFocusChange, placeholder = 'Search genials', autoFocus },
  ref,
) {
  const input = useRef<ComponentRef<typeof TextInput>>(null);
  const [focused, setFocused] = useState(false);
  useImperativeHandle(ref, () => ({ blur: () => input.current?.blur() }), []);

  const focus = (on: boolean) => {
    setFocused(on);
    onFocusChange?.(on);
  };

  return (
    <View style={styles.row}>
      <View style={styles.field}>
        <Icon name="search" size={20} color={colors.text.secondary} />
        <TextInput
          ref={input}
          testID="search-field"
          accessibilityLabel={placeholder}
          value={value}
          onChangeText={onChangeText}
          onFocus={() => focus(true)}
          onBlur={() => focus(false)}
          autoFocus={autoFocus}
          placeholder={placeholder}
          placeholderTextColor={colors.text.secondary}
          autoCapitalize="none"
          autoCorrect={false}
          returnKeyType="search"
          clearButtonMode="never"
          style={styles.input}
        />
        {value ? (
          <IconButton
            icon="close"
            label="Clear search"
            size={18}
            color={colors.text.secondary}
            style={styles.clear}
            onPress={() => onChangeText('')}
          />
        ) : null}
      </View>
      {focused ? (
        <Tap
          accessibilityRole="button"
          accessibilityLabel="Cancel"
          style={styles.cancel}
          onPress={() => {
            onChangeText('');
            input.current?.blur();
          }}
        >
          <Text variant="body">Cancel</Text>
        </Tap>
      ) : null}
    </View>
  );
});

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    paddingHorizontal: space.lg,
    paddingBottom: space.md,
  },
  field: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    height: 52,
    paddingLeft: space.md,
    borderRadius: radius.lg,
    backgroundColor: colors.fieldFill,
  },
  input: {
    flex: 1,
    height: 52,
    fontFamily: fonts.regular,
    fontSize: fontSize.lg,
    color: colors.text.primary,
  },
  clear: { minWidth: 44, minHeight: 44 },
  cancel: { minHeight: 44, justifyContent: 'center' },
});
