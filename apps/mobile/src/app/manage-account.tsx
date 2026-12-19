import { useEffect, useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import { useMe } from '@/api/hooks/me';
import { ChangeEmailForm } from '@/components/account/ChangeEmailForm';
import { ChangePasswordForm } from '@/components/account/ChangePasswordForm';
import { RowsSkeleton } from '@/components/Skeleton';
import { Button, ErrorState, Text } from '@/components/ui';
import { FORM_KEYBOARD } from '@/lib/keyboard';
import { loadKnownEmail } from '@/lib/knownEmail';
import { usePendingEmail } from '@/lib/usePendingEmail';
import { space } from '@/theme';

/** The account's address and password, on one page. */
export default function ManageAccountScreen() {
  const me = useMe();
  const pending = usePendingEmail();
  const [address, setAddress] = useState<string | null>(null);
  const owner = me.data?.id;
  useEffect(() => {
    if (owner) void loadKnownEmail(owner).then(setAddress);
  }, [owner]);

  if (!me.data) {
    return me.isError ? (
      <ErrorState error={me.error} onRetry={() => me.refetch()} />
    ) : (
      <RowsSkeleton />
    );
  }
  const { email_confirmed: confirmed, has_password: hasPassword } = me.data;
  const state = confirmed ? 'Confirmed' : 'Not confirmed yet';

  return (
    <ScrollView contentContainerStyle={styles.container} {...FORM_KEYBOARD}>
      <View style={styles.section}>
        <Text variant="title" accessibilityRole="header">
          Email
        </Text>
        <View>
          <Text variant="bodyStrong">{address ?? state}</Text>
          {address ? (
            <Text variant="small" tone="secondary">
              {state}
            </Text>
          ) : null}
        </View>
        {pending ? (
          <View style={styles.waiting}>
            <Text tone="secondary">Waiting for the code we sent to {pending}</Text>
            <Button
              title="Enter the code"
              variant="secondary"
              onPress={() =>
                router.push({
                  pathname: '/confirm-email',
                  params: { email: pending, change: '1' },
                })
              }
            />
          </View>
        ) : confirmed ? null : (
          <Button
            title="Confirm now"
            variant="secondary"
            onPress={() => router.push('/confirm-email')}
          />
        )}
        {/* An Apple account has no password: neither form applies to it. */}
        {hasPassword ? <ChangeEmailForm /> : null}
      </View>
      {hasPassword ? (
        <View style={styles.section}>
          <Text variant="title" accessibilityRole="header">
            Password
          </Text>
          <ChangePasswordForm />
        </View>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { padding: space.xl, gap: space.xxl },
  section: { gap: space.md },
  waiting: { gap: space.sm },
});
