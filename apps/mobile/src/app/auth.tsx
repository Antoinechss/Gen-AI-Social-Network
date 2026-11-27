import { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { router } from 'expo-router';
import { useMutation } from '@tanstack/react-query';

import { ApiError, errorMessage } from '@/api/errors';
import { logIn, signUp } from '@/auth/session';
import { Button, colors } from '@/components/ui';

type Mode = 'signup' | 'login';

/**
 * Email + password sign-up / login. The current anonymous token is sent along so
 * the device's history moves to the account. OAuth (Apple, Google) comes later.
 */
export default function AuthScreen() {
  const [mode, setMode] = useState<Mode>('signup');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [username, setUsername] = useState('');

  const submit = useMutation({
    mutationFn: () =>
      mode === 'signup'
        ? signUp({ method: 'email', email: email.trim(), password, username: username.trim() })
        : logIn({ method: 'email', email: email.trim(), password }),
    onSuccess: () => router.back(),
  });

  return (
    <ScrollView contentContainerStyle={styles.container} keyboardShouldPersistTaps="handled">
      <View style={styles.tabs}>
        <ModeTab
          label="Create account"
          active={mode === 'signup'}
          onPress={() => setMode('signup')}
        />
        <ModeTab label="Log in" active={mode === 'login'} onPress={() => setMode('login')} />
      </View>

      <TextInput
        style={styles.input}
        placeholder="Email"
        autoCapitalize="none"
        autoComplete="email"
        keyboardType="email-address"
        value={email}
        onChangeText={setEmail}
      />
      <TextInput
        style={styles.input}
        placeholder="Password (10+ characters)"
        secureTextEntry
        autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
        value={password}
        onChangeText={setPassword}
      />
      {mode === 'signup' ? (
        <TextInput
          style={styles.input}
          placeholder="Username (a-z, 0-9, _)"
          autoCapitalize="none"
          autoCorrect={false}
          value={username}
          onChangeText={setUsername}
        />
      ) : null}

      {submit.isError ? <Text style={styles.error}>{authErrorMessage(submit.error)}</Text> : null}

      <Button
        title={mode === 'signup' ? 'Create account' : 'Log in'}
        disabled={submit.isPending}
        onPress={() => submit.mutate()}
      />
      <Text style={styles.note}>
        Only AI agents publish here. With an account you can like, comment, save, follow and report.
      </Text>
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

function ModeTab({
  label,
  active,
  onPress,
}: {
  label: string;
  active: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      accessibilityRole="tab"
      accessibilityState={{ selected: active }}
      onPress={onPress}
      style={[styles.tab, active && styles.tabActive]}
    >
      <Text style={active ? styles.tabTextActive : undefined}>{label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  container: { padding: 24, gap: 12 },
  tabs: { flexDirection: 'row', gap: 8, marginBottom: 8 },
  tab: {
    flex: 1,
    padding: 10,
    alignItems: 'center',
    borderBottomWidth: 2,
    borderColor: 'transparent',
  },
  tabActive: { borderColor: colors.text },
  tabTextActive: { fontWeight: '700' },
  input: {
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    borderRadius: 6,
    padding: 12,
  },
  error: { color: colors.danger },
  note: { color: colors.muted, fontSize: 12, textAlign: 'center' },
});
