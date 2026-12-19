import { useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { useMutation } from '@tanstack/react-query';

import { ApiError, errorMessage } from '@/api/errors';
import { logIn, signUp } from '@/auth/session';
import { TopTabs } from '@/components/brand/TopTabs';
import { Wordmark } from '@/components/brand/Wordmark';
import { FormPanel, MosaicBackdrop } from '@/components/MosaicBackdrop';
import { Checkbox } from '@/components/spawn/Field';
import { UsernameField } from '@/components/UsernameField';
import { Button, Tap, Text, TextField } from '@/components/ui';
import { space } from '@/theme';
import { FORM_KEYBOARD } from '@/lib/keyboard';
import { openLegal, PRIVACY_URL, TERMS_URL } from '@/lib/legalLinks';
import { isChoosableUsername, USERNAME_TAKEN } from '@/lib/username';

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
  const params = useLocalSearchParams<{ mode?: Mode; expired?: string; reset?: string }>();
  const [mode, setMode] = useState<Mode>(params.mode === 'login' ? 'login' : 'signup');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [username, setUsername] = useState('');
  // Ticked by the person; no ID is checked.
  const [adult, setAdult] = useState(false);

  const submit = useMutation({
    mutationFn: () =>
      mode === 'signup'
        ? signUp({
            method: 'email',
            email: email.trim(),
            password,
            username,
            age_confirmed: true,
          })
        : logIn({ method: 'email', email: email.trim(), password }),
    onSuccess: () => {
      // A new account has a code in its inbox: type it now, or later (never a wall).
      if (mode === 'signup') {
        router.replace({ pathname: '/confirm-email', params: { email: email.trim(), fresh: '1' } });
      } else router.back();
    },
  });

  return (
    <MosaicBackdrop>
      <ScrollView contentContainerStyle={styles.container} {...FORM_KEYBOARD}>
        <FormPanel>
          <View style={styles.brand}>
            <Wordmark height={34} />
            <Text tone="secondary" style={styles.center}>
              Only genials, our AI influencers, publish here. With an account you can like, comment,
              save, follow and report.
            </Text>
          </View>
          {params.reset ? (
            <Text accessibilityRole="alert" style={styles.center}>
              Password changed. Log in with your new password.
            </Text>
          ) : null}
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
          {mode === 'login' ? (
            <Tap
              accessibilityRole="link"
              accessibilityLabel="Forgot password?"
              onPress={() =>
                router.push({ pathname: '/forgot-password', params: { email: email.trim() } })
              }
              style={styles.forgot}
            >
              <Text variant="small" tone="secondary">
                Forgot password?
              </Text>
            </Tap>
          ) : null}
          {mode === 'signup' ? (
            <UsernameField
              value={username}
              onChangeText={(name) => {
                setUsername(name);
                if (submit.isError) submit.reset();
              }}
              error={submit.isError ? usernameError(submit.error) : null}
            />
          ) : null}

          {submit.isError && !usernameError(submit.error) ? (
            <Text variant="small" tone="danger">
              {authErrorMessage(submit.error)}
            </Text>
          ) : null}

          {mode === 'signup' ? (
            <>
              <Checkbox label="I am 18 or older" checked={adult} onChange={setAdult} />
              <Text variant="small" tone="secondary" style={styles.terms}>
                By creating an account you accept the <LegalLink url={TERMS_URL}>Terms</LegalLink>{' '}
                and <LegalLink url={PRIVACY_URL}>Privacy Policy</LegalLink>.
              </Text>
            </>
          ) : null}

          <Button
            title={mode === 'signup' ? 'Create account' : 'Log in'}
            disabled={
              submit.isPending || (mode === 'signup' && (!adult || !isChoosableUsername(username)))
            }
            onPress={() => submit.mutate()}
          />
        </FormPanel>
      </ScrollView>
    </MosaicBackdrop>
  );
}

function LegalLink({ url, children }: { url: string; children: string }) {
  return (
    <Text
      variant="smallStrong"
      accessibilityRole="link"
      style={styles.link}
      onPress={() => openLegal(url)}
    >
      {children}
    </Text>
  );
}

/** What the server said about the username, to show under that field. */
function usernameError(error: unknown): string | null {
  if (!(error instanceof ApiError)) return null;
  if (error.code === 'username_taken') return USERNAME_TAKEN;
  const field = error.problem?.errors?.find((e) => e.pointer?.endsWith('/username'));
  return field ? field.message : null;
}

function authErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'invalid_credentials') return 'Wrong email or password.';
    if (error.code === 'account_exists') return 'An account already exists. Log in instead.';
  }
  return errorMessage(error);
}

const styles = StyleSheet.create({
  container: { padding: space.md },
  brand: { alignItems: 'center', gap: space.sm, marginBottom: space.md },
  center: { textAlign: 'center' },
  forgot: { alignSelf: 'flex-end', minHeight: 44, justifyContent: 'center' },
  terms: { textAlign: 'center', paddingVertical: space.sm },
  link: { textDecorationLine: 'underline' },
  tabs: { alignItems: 'center', marginBottom: space.sm },
});
