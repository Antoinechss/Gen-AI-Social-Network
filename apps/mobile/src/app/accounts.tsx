import { useState } from 'react';
import { ScrollView, StyleSheet, useWindowDimensions, View } from 'react-native';
import { router } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useMe } from '@/api/hooks/me';
import { switchAccount } from '@/auth/session';
import { selectAccounts, selectUser, useAuthStore } from '@/auth/store';
import { MAX_ACCOUNTS, type AccountEntry } from '@/auth/tokenStorage';
import { Icon } from '@/components/icons/Icon';
import { Avatar, ListRow, Text } from '@/components/ui';
import { appEventQueue } from '@/views/appEvents';
import { viewQueue } from '@/views/appViewQueue';
import { colors, radius, sheetGrabber, space } from '@/theme';

/**
 * The accounts signed in on this phone: pick one to switch to it at once, or add another. Opens
 * from the username at the top of My account.
 */
export default function AccountsSheet() {
  const insets = useSafeAreaInsets();
  const { height } = useWindowDimensions();
  const accounts = useAuthStore(selectAccounts);
  const currentId = useAuthStore(selectUser)?.id;
  const [busy, setBusy] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const full = accounts.length >= MAX_ACCOUNTS;
  const me = useMe();

  async function choose(account: AccountEntry) {
    if (busy) return;
    if (account.id === currentId && !account.expired) {
      router.back();
      return;
    }
    if (account.expired) {
      // Its session ended: it signs in again, here, like any account.
      router.replace({ pathname: '/auth', params: { mode: 'login', expired: account.username } });
      return;
    }
    setBusy(account.id);
    setFailed(false);
    // What this account watched is sent under its own name, before the next one takes over.
    await Promise.allSettled([viewQueue.flush(), appEventQueue.flush()]);
    const result = await switchAccount(account.id);
    setBusy(null);
    if (result === 'switched') router.back();
    else if (result === 'expired') {
      // Its session ran out: it signs in again, here, like any account.
      router.replace({ pathname: '/auth', params: { mode: 'login', expired: account.username } });
    } else setFailed(true);
  }

  return (
    <View style={[styles.container, { paddingBottom: Math.max(insets.bottom, space.xl) }]}>
      <View style={styles.handle} />
      <Text variant="heading" accessibilityRole="header" style={styles.title}>
        Accounts
      </Text>
      {/* Up to ten accounts: the list scrolls inside the sheet, Add account stays in reach. */}
      <ScrollView style={{ maxHeight: height * 0.5 }} bounces={false}>
        {accounts.map((account) => (
          <ListRow
            key={account.id}
            title={`@${account.username}`}
            subtitle={
              account.expired
                ? 'Signed out. Sign in again.'
                : account.id === currentId && me.data?.confirmation_prompt
                  ? 'Confirm your email'
                  : undefined
            }
            left={<Avatar name={account.username} size={44} />}
            right={
              account.id === currentId ? (
                <View accessible accessibilityLabel="Current account">
                  <Icon name="check" size={20} color={colors.text.primary} />
                </View>
              ) : (
                <View style={styles.noCheck} />
              )
            }
            onPress={() => void choose(account)}
          />
        ))}
      </ScrollView>
      <ListRow
        title="Add account"
        subtitle={full ? `${MAX_ACCOUNTS} accounts is the most on one phone.` : undefined}
        left={
          <View style={styles.plus}>
            <Icon name="plus" size={20} color={colors.text.primary} />
          </View>
        }
        onPress={
          full || busy
            ? undefined
            : () => router.replace({ pathname: '/auth', params: { mode: 'login' } })
        }
        right={<View style={styles.noCheck} />}
      />
      {failed ? (
        <Text variant="small" tone="danger" style={styles.error}>
          Couldn’t switch. Check your connection and try again.
        </Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { paddingTop: space.xl, backgroundColor: colors.bg.surface },
  handle: {
    alignSelf: 'center',
    ...sheetGrabber,
    borderRadius: radius.sm,
    backgroundColor: colors.border,
  },
  title: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: space.sm },
  noCheck: { width: 20 },
  plus: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  error: { paddingHorizontal: space.lg, paddingTop: space.sm },
});
