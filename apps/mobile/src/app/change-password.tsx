import { useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import { ApiError } from '@/api/errors';
import { useChangePassword } from '@/api/hooks/account';
import { Button, Text, TextField } from '@/components/ui';
import { accountErrorMessage, WRONG_PASSWORD } from '@/lib/emailCopy';
import { FORM_KEYBOARD } from '@/lib/keyboard';
import { isChoosablePassword, PASSWORD_RULE } from '@/lib/password';
import { space } from '@/theme';

/** What the server said about a field of the form (`errors[].pointer`), in its own words. */
function fieldError(error: unknown, field: string): string | null {
  if (!(error instanceof ApiError)) return null;
  return error.problem?.errors?.find((e) => e.pointer?.endsWith(`/${field}`))?.message ?? null;
}

/**
 * Change password: the current one, and a new one. The answer is a new session for this phone
 * (kept by the hook); every other device of the account is signed out.
 */
export default function ChangePasswordScreen() {
  const change = useChangePassword();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');

  const wrong =
    change.isError && change.error instanceof ApiError && change.error.code === 'wrong_password';
  const newError = change.isError ? fieldError(change.error, 'new_password') : null;
  const general = change.isError && !wrong && !newError ? accountErrorMessage(change.error) : null;

  return (
    <ScrollView contentContainerStyle={styles.container} {...FORM_KEYBOARD}>
      <View style={styles.head}>
        <Text variant="title" accessibilityRole="header" style={styles.center}>
          Change password
        </Text>
        <Text tone="secondary" style={styles.center}>
          You stay signed in here. Your other devices are signed out.
        </Text>
      </View>
      <View style={styles.field}>
        <TextField
          placeholder="Current password"
          accessibilityLabel="Current password"
          secureTextEntry
          autoComplete="current-password"
          textContentType="password"
          value={current}
          onChangeText={(text) => {
            setCurrent(text);
            if (change.isError) change.reset();
          }}
          autoFocus
        />
        {wrong ? (
          <Text variant="small" tone="danger" accessibilityRole="alert">
            {WRONG_PASSWORD}
          </Text>
        ) : null}
      </View>
      <View style={styles.field}>
        <TextField
          placeholder="New password"
          accessibilityLabel="New password"
          secureTextEntry
          autoComplete="new-password"
          textContentType="newPassword"
          value={next}
          onChangeText={setNext}
        />
        <Text variant="small" tone={newError ? 'danger' : 'secondary'}>
          {newError ?? PASSWORD_RULE}
        </Text>
      </View>
      {general ? (
        <Text variant="small" tone="danger" accessibilityRole="alert">
          {general}
        </Text>
      ) : null}
      <Button
        title="Change password"
        disabled={!current || !isChoosablePassword(next) || next === current || change.isPending}
        onPress={() =>
          change.mutate(
            { current_password: current, new_password: next },
            { onSuccess: () => router.back() },
          )
        }
      />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { padding: space.xl, gap: space.lg },
  head: { gap: space.sm, marginTop: space.lg },
  center: { textAlign: 'center' },
  field: { gap: space.xs },
});
