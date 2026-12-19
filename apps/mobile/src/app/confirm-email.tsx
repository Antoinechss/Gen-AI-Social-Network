import { useEffect, useRef, useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';

import { useConfirmEmail, useSendEmailCode } from '@/api/hooks/email';
import { useMe } from '@/api/hooks/me';
import { selectUser, useAuthStore } from '@/auth/store';
import { CODE_LENGTH, CodeBoxes } from '@/components/CodeBoxes';
import { Button, Tap, Text } from '@/components/ui';
import { accountErrorMessage } from '@/lib/emailCopy';
import { FORM_KEYBOARD } from '@/lib/keyboard';
import { saveKnownEmail } from '@/lib/knownEmail';
import { clearPendingEmail, loadPendingEmail } from '@/lib/pendingEmail';
import { useCountdown } from '@/lib/useCountdown';
import { space } from '@/theme';

/** The server allows a new code to an address once a minute. */
const RESEND_AFTER_S = 60;

/**
 * Check your email: the 6-digit code the server sent, to confirm the address. Reached from
 * sign-up (`email` is what was typed, `fresh` says a code has just been sent), from My account,
 * from the reminder banner and from a comment, nudge or spawn that needs it. Never a wall:
 * Later closes it.
 */
export default function ConfirmEmailScreen() {
  const { email, fresh, change } = useLocalSearchParams<{
    email?: string;
    fresh?: string;
    /** The code is for a new address: the account may well be confirmed already. */
    change?: string;
  }>();
  const me = useMe();
  const owner = useAuthStore(selectUser)?.id;
  const confirm = useConfirmEmail();
  const send = useSendEmailCode();
  const wait = useCountdown(fresh === '1' ? RESEND_AFTER_S : 0);
  const [code, setCode] = useState('');
  const [resent, setResent] = useState(false);
  const tried = useRef('');

  const done = change !== '1' && me.data?.email_confirmed === true;
  useEffect(() => {
    if (done) router.back();
  }, [done]);

  function submit(digits: string) {
    if (digits.length !== CODE_LENGTH || confirm.isPending) return;
    tried.current = digits;
    confirm.mutate(digits, {
      onSuccess: async () => {
        // A change of address that was waiting on this code is done.
        if (owner) {
          const address = await loadPendingEmail(owner);
          if (address) await saveKnownEmail(owner, address);
          await clearPendingEmail(owner);
        }
        router.back();
      },
    });
  }

  function type(digits: string) {
    setCode(digits);
    setResent(false);
    if (confirm.isError) confirm.reset();
    // Typed, pasted or suggested by iOS: the sixth digit sends it.
    if (digits.length === CODE_LENGTH && digits !== tried.current) submit(digits);
  }

  function resend() {
    setResent(false);
    send.mutate(undefined, {
      onSuccess: (result) => {
        if (result === 'confirmed') return;
        setCode('');
        tried.current = '';
        confirm.reset();
        setResent(true);
        wait.start(RESEND_AFTER_S);
      },
      onError: (error) => {
        const seconds = (error as { retryAfter?: number | null }).retryAfter;
        if (seconds) wait.start(seconds);
      },
    });
  }

  // A change of address sends its code to the new one, which only `email` names.
  const to = email || (change === '1' ? null : me.data?.email);
  const sentTo = to ? `We sent a code to ${to}.` : 'We sent a code to your email.';
  return (
    <ScrollView contentContainerStyle={styles.container} {...FORM_KEYBOARD}>
      <View style={styles.head}>
        <Text variant="title" accessibilityRole="header" style={styles.center}>
          Check your email
        </Text>
        <Text tone="secondary" style={styles.center}>
          {sentTo} Type the 6 digits to confirm it. The code works for 15 minutes.
        </Text>
      </View>

      <CodeBoxes
        value={code}
        onChangeText={type}
        editable={!confirm.isPending}
        invalid={confirm.isError}
        autoFocus
      />

      {confirm.isError ? (
        <Text variant="small" tone="danger" accessibilityRole="alert" style={styles.center}>
          {accountErrorMessage(confirm.error)}
        </Text>
      ) : resent ? (
        <Text variant="small" tone="secondary" accessibilityRole="alert" style={styles.center}>
          A new code is on its way.
        </Text>
      ) : null}
      {send.isError ? (
        <Text variant="small" tone="danger" accessibilityRole="alert" style={styles.center}>
          {accountErrorMessage(send.error)}
        </Text>
      ) : null}

      <Button
        title="Confirm"
        disabled={code.length !== CODE_LENGTH || confirm.isPending}
        onPress={() => submit(code)}
      />
      <Button
        title={wait.left > 0 ? `New code in ${wait.left}s` : 'Send a new code'}
        variant="secondary"
        disabled={wait.left > 0 || send.isPending}
        onPress={resend}
      />
      <Tap
        accessibilityRole="button"
        accessibilityLabel="Later"
        onPress={() => router.back()}
        style={styles.later}
      >
        <Text tone="secondary">Later</Text>
      </Tap>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { padding: space.xl, gap: space.lg },
  head: { gap: space.sm, marginTop: space.lg },
  center: { textAlign: 'center' },
  later: {
    alignSelf: 'center',
    minHeight: 44,
    justifyContent: 'center',
    paddingHorizontal: space.lg,
  },
});
