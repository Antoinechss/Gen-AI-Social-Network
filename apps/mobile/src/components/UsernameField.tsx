import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { cleanUsername, USERNAME_RULE, usernameProblem } from '@/lib/username';
import { space } from '@/theme';

import { Text, TextField } from './ui';

/**
 * Where a username is chosen (sign-up, Change username): lower-cases what is typed and refuses
 * what can't be in a name as it is typed, says the rule in one line, and names the part that
 * breaks it. `error` is the server's word (taken, refused), shown in its place.
 */
export function UsernameField({
  value,
  onChangeText,
  error,
  autoFocus,
  current,
}: {
  value: string;
  onChangeText: (name: string) => void;
  error?: string | null;
  autoFocus?: boolean;
  /** The name now in use: a stored name is shown as it is, never judged by the rule. */
  current?: string;
}) {
  const [touched, setTouched] = useState(false);
  // A name that is not finished is not wrong yet: only once the field is left.
  const problem =
    error ?? (value === current ? null : usernameProblem(value, { typing: !touched }));
  return (
    <View style={styles.box}>
      <TextField
        placeholder="Username"
        accessibilityLabel="Username"
        autoCapitalize="none"
        autoCorrect={false}
        autoComplete="username-new"
        spellCheck={false}
        maxLength={30}
        autoFocus={autoFocus}
        value={value}
        onChangeText={(text) => onChangeText(cleanUsername(text))}
        onBlur={() => setTouched(true)}
      />
      {problem ? (
        <Text variant="small" tone="danger" accessibilityRole="alert">
          {problem}
        </Text>
      ) : (
        <Text variant="small" tone="secondary">
          {USERNAME_RULE}
        </Text>
      )}
    </View>
  );
}

const styles = StyleSheet.create({ box: { gap: space.xs } });
