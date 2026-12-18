import { useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';

import { ApiError } from '@/api/errors';
import { useForgotPassword, useResetPassword } from '@/api/hooks/account';
import { CODE_LENGTH, CodeBoxes } from '@/components/CodeBoxes';
import { Button, Tap, Text, TextField } from '@/components/ui';
import { accountErrorMessage } from '@/lib/emailCopy';
import { FORM_KEYBOARD } from '@/lib/keyboard';
import { isChoosablePassword, PASSWORD_RULE } from '@/lib/password';
import { useCountdown } from '@/lib/useCountdown';
import { space } from '@/theme';

/** One request an address a minute. */
const RESEND_AFTER_S = 60;

/** What the server said about the new password's field, in its own words. */
function passwordError(error: unknown): string | null {
  if (!(error instanceof ApiError)) return null;
  return error.problem?.errors?.find((e) => e.pointer?.endsWith('/new_password'))?.message ?? null;
}

/**
 * Forgot password, in two steps on one screen: the address, then the code and a new password.
 * The first step always says the same thing ("If this address has an account…"), whatever the
 * address: the server never tells, so the app doesn't either. Done, it goes back to Log in.
 */
export default function ForgotPasswordScreen() {
  const params = useLocalSearchParams<{ email?: string }>();
  const [email, setEmail] = useState(params.email ?? '');
  const [step, setStep] = useState<'address' | 'code'>('address');
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const forgot = useForgotPassword();
  const reset = useResetPassword();
  const wait = useCountdown(0);

  function sendCode() {
    forgot.mutate(email.trim(), {
      onSuccess: () => {
        setStep('code');
        wait.start(RESEND_AFTER_S);
      },
      onError: (error) => {
        const seconds = error instanceof ApiError ? error.retryAfter : null;
        if (seconds) wait.start(seconds);
      },
    });
  }

  function change() {
    reset.mutate(
      { email: email.trim(), code, new_password: password },
      {
        onSuccess: () =>
          router.replace({ pathname: '/auth', params: { mode: 'login', reset: '1' } }),
      },
    );
  }

  if (step === 'address') {
    return (
      <ScrollView contentContainerStyle={styles.container} {...FORM_KEYBOARD}>
        <View style={styles.head}>
          <Text variant="title" accessibilityRole="header" style={styles.center}>
            Forgot your password?
          </Text>
          <Text tone="secondary" style={styles.center}>
            Type your email and we will send you a code to choose a new one.
          </Text>
        </View>
        <TextField
          placeholder="Email"
          accessibilityLabel="Email"
          autoCapitalize="none"
          autoComplete="email"
          keyboardType="email-address"
          value={email}
          onChangeText={setEmail}
          autoFocus
        />
        {forgot.isError ? (
          <Text variant="small" tone="danger" accessibilityRole="alert">
            {accountErrorMessage(forgot.error)}
          </Text>
        ) : null}
        <Button
          title="Send code"
          disabled={!email.trim() || forgot.isPending || wait.left > 0}
          onPress={sendCode}
        />
        {wait.left > 0 ? (
          <Text variant="small" tone="secondary" style={styles.center}>
            {`Try again in ${wait.left} ${wait.left === 1 ? 'second' : 'seconds'}`}
          </Text>
        ) : null}
      </ScrollView>
    );
  }

  const fieldError = reset.isError ? passwordError(reset.error) : null;
  return (
    <ScrollView contentContainerStyle={styles.container} {...FORM_KEYBOARD}>
      <View style={styles.head}>
        <Text variant="title" accessibilityRole="header" style={styles.center}>
          Check your email
        </Text>
        <Text tone="secondary" style={styles.center}>
          If this address has an account, we sent a code. Type it, then choose a new password.
        </Text>
      </View>
      <CodeBoxes value={code} onChangeText={setCode} editable={!reset.isPending} autoFocus />
      <View style={styles.field}>
        <TextField
          placeholder="New password"
          accessibilityLabel="New password"
          secureTextEntry
          autoComplete="new-password"
          textContentType="newPassword"
          value={password}
          onChangeText={setPassword}
        />
        <Text variant="small" tone={fieldError ? 'danger' : 'secondary'}>
          {fieldError ?? PASSWORD_RULE}
        </Text>
      </View>
      {reset.isError && !fieldError ? (
        <Text variant="small" tone="danger" accessibilityRole="alert">
          {accountErrorMessage(reset.error)}
        </Text>
      ) : null}
      <Button
        title="Change password"
        disabled={code.length !== CODE_LENGTH || !isChoosablePassword(password) || reset.isPending}
        onPress={change}
      />
      <Button
        title={wait.left > 0 ? `New code in ${wait.left}s` : 'Send a new code'}
        variant="secondary"
        disabled={wait.left > 0 || forgot.isPending}
        onPress={sendCode}
      />
      <Tap
        accessibilityRole="button"
        accessibilityLabel="Use another address"
        onPress={() => {
          setStep('address');
          setCode('');
          reset.reset();
        }}
        style={styles.later}
      >
        <Text tone="secondary">Use another address</Text>
      </Tap>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { padding: space.xl, gap: space.lg },
  head: { gap: space.sm, marginTop: space.lg },
  center: { textAlign: 'center' },
  field: { gap: space.xs },
  later: {
    alignSelf: 'center',
    minHeight: 44,
    justifyContent: 'center',
    paddingHorizontal: space.lg,
  },
});
