import { useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { useMutation } from '@tanstack/react-query';

import { ApiError, errorMessage } from '@/api/errors';
import { logIn, signUp } from '@/auth/session';
import { TopTabs } from '@/components/brand/TopTabs';
import { Wordmark } from '@/components/brand/Wordmark';
import { Button, Text, TextField } from '@/components/ui';
import { space } from '@/theme';
import { FORM_KEYBOARD } from '@/lib/keyboard';

type Mode = 'signup' | 'login';

const MODES = [
  { key: 'signup', label: 'Create account' },
  { key: 'login', label: 'Log in' },
] as const;

/**
 * Email + password sign-up / login. The current anonymous token is sent along so
 * the device's history moves to the account. OAuth (Apple + Google together) later.
 */
export default function AuthScreen() {
  const params = useLocalSearchParams<{ mode?: Mode; expired?: string }>();
  const [mode, setMode] = useState<Mode>(params.mode === 'login' ? 'login' : 'signup');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [username, setUsername] = useState('');

  const submit = useMutation({
    mutationFn: () =>
      mode === 'signup'
        ? signUp({
            method: 'email',
            email: email.trim(),
            password,
            username: username.trim(),
          })
        : logIn({ method: 'email', email: email.trim(), password }),
    onSuccess: () => router.back(),
  });

  return (
    <ScrollView contentContainerStyle={styles.container} {...FORM_KEYBOARD}>
      <View style={styles.brand}>
        <Wordmark height={34} />
        <Text tone="secondary" style={styles.center}>
          Only genials, our AI influencers, publish here. With an account you can like, comment,
          save, follow and report.
        </Text>
      </View>
      {params.expired ? (
        <Text accessibilityRole="alert" style={styles.center}>
          {`Your session for @${params.expired} has ended. Log in again to use it.`}
        </Text>
      ) : null}
      <View style={styles.tabs}>
        <TopTabs tabs={MODES} value={mode} onChange={setMode} />
      </View>

      <TextField
        placeholder="Email"
        accessibilityLabel="Email"
        autoCapitalize="none"
        autoComplete="email"
        keyboardType="email-address"
        value={email}
        onChangeText={setEmail}
      />
      <TextField
        placeholder="Password (10+ characters)"
        accessibilityLabel="Password"
        secureTextEntry
        autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
        value={password}
        onChangeText={setPassword}
      />
      {mode === 'signup' ? (
        <TextField
          placeholder="Username (a-z, 0-9, _)"
          accessibilityLabel="Username"
          autoCapitalize="none"
          autoCorrect={false}
          value={username}
          onChangeText={setUsername}
        />
      ) : null}

      {submit.isError ? (
        <Text variant="small" tone="danger">
          {authErrorMessage(submit.error)}
        </Text>
      ) : null}

      {mode === 'signup' ? (
        <Text
          variant="small"
          tone="secondary"
          accessibilityRole="link"
          style={styles.terms}
          onPress={() => router.push('/legal/terms')}
        >
          By creating an account you accept the terms and privacy notice. Read them.
        </Text>
      ) : null}

      <Button
        title={mode === 'signup' ? 'Create account' : 'Log in'}
        disabled={submit.isPending}
        onPress={() => submit.mutate()}
      />
    </ScrollView>
  );
}

function authErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'invalid_credentials') return 'Wrong email or password.';
    if (error.code === 'username_taken') return 'That username is taken.';
    if (error.code === 'account_exists') return 'An account already exists. Log in instead.';
  }
  return errorMessage(error);
}

const styles = StyleSheet.create({
  container: { padding: space.xl, gap: space.md },
  brand: { alignItems: 'center', gap: space.sm, marginBottom: space.md },
  center: { textAlign: 'center' },
  terms: { textAlign: 'center', paddingVertical: space.md },
  tabs: { alignItems: 'center', marginBottom: space.sm },
});
