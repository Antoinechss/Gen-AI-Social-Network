import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import { ApiError } from '@/api/errors';
import { useChangeEmail } from '@/api/hooks/account';
import { selectUser, useAuthStore } from '@/auth/store';
import { Button, Text, TextField } from '@/components/ui';
import { accountErrorMessage, WRONG_PASSWORD } from '@/lib/emailCopy';
import { savePendingEmail } from '@/lib/pendingEmail';
import { space } from '@/theme';

/**
 * Change email: the new address and the password that allows it. The code goes to the new
 * address (typed on Check your email); the old address stays in use until then, and gets a
 * warning from us.
 */
export function ChangeEmailForm() {
  const owner = useAuthStore(selectUser)?.id;
  const change = useChangeEmail();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');

  const wrong =
    change.isError && change.error instanceof ApiError && change.error.code === 'wrong_password';
  const general = change.isError && !wrong ? accountErrorMessage(change.error) : null;

  function save() {
    const address = email.trim();
    change.mutate(
      { new_email: address, password },
      {
        onSuccess: async () => {
          // The server never returns an address: keep this one to say what is being waited for.
          if (owner) await savePendingEmail(owner, address);
          router.replace({
            pathname: '/confirm-email',
            params: { email: address, fresh: '1', change: '1' },
          });
        },
      },
    );
  }

  return (
    <View style={styles.form}>
      <Text tone="secondary">
        We send a code to the new address. Your old address gets a warning from us, in case it
        wasn’t you.
      </Text>
      <TextField
        placeholder="New email"
        accessibilityLabel="New email"
        autoCapitalize="none"
        autoComplete="email"
        keyboardType="email-address"
        value={email}
        onChangeText={(text) => {
          setEmail(text);
          if (change.isError) change.reset();
        }}
      />
      <View style={styles.field}>
        <TextField
          placeholder="Your password"
          accessibilityLabel="Password"
          secureTextEntry
          autoComplete="current-password"
          textContentType="password"
          value={password}
          onChangeText={(text) => {
            setPassword(text);
            if (change.isError) change.reset();
          }}
        />
        {wrong ? (
          <Text variant="small" tone="danger" accessibilityRole="alert">
            {WRONG_PASSWORD}
          </Text>
        ) : null}
      </View>
      {general ? (
        <Text variant="small" tone="danger" accessibilityRole="alert">
          {general}
        </Text>
      ) : null}
      <Button
        title="Send code"
        disabled={!email.trim() || !password || change.isPending}
        onPress={save}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  form: { gap: space.md },
  field: { gap: space.xs },
});
