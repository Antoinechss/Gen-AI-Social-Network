import { useRef, useState, type ComponentRef } from 'react';
import { Alert, ScrollView, StyleSheet, View } from 'react-native';
import { router, type Href } from 'expo-router';

import { ApiError, errorMessage } from '@/api/errors';
import { useMe, useUpdateUsername, useWithdrawAiConsent } from '@/api/hooks/me';
import type { AiConsent } from '@/api/types';
import { signOut, signOutAll } from '@/auth/session';
import { selectAccounts, selectUser, useAuthStore } from '@/auth/store';
import type { IconName } from '@/components/icons/Icon';
import { Icon } from '@/components/icons/Icon';
import { JoinShow } from '@/components/JoinShow';
import { LegalLinks } from '@/components/LegalLinks';
import { UnderTitle } from '@/components/TabStack';
import { ConfirmReminder } from '@/components/ConfirmReminder';
import { UsernameField } from '@/components/UsernameField';
import { Avatar, Button, ListRow, Tap, Text } from '@/components/ui';
import { usePendingEmail } from '@/lib/usePendingEmail';
import { LEGAL_LINKS, openLegal } from '@/lib/legalLinks';
import { useRetapScrollToTop } from '@/lib/useRetapScrollToTop';
import { isChoosableUsername, USERNAME_TAKEN } from '@/lib/username';
import { colors, radius, space } from '@/theme';
import { FORM_KEYBOARD } from '@/lib/keyboard';

export default function MeScreen() {
  const storedUser = useAuthStore(selectUser);
  if (!storedUser) return <AnonymousMe />;
  return <SignedInMe />;
}

function AnonymousMe() {
  return (
    <UnderTitle>
      <JoinShow>
        <Button
          title="About and legal"
          variant="secondary"
          onPress={() => router.push('/me/about')}
        />
        <LegalLinks />
      </JoinShow>
    </UnderTitle>
  );
}

/** A row leads to a screen of the app (`href`) or to a web page (`url`). */
type Row = { label: string; icon: IconName } & ({ href: Href } | { url: string });

const LEGAL: Row[] = LEGAL_LINKS.map((link) => ({ ...link, icon: 'flag' }));

/** Top to bottom: you, plans, settings, then the legal pages and About and legal. */
const YOU: Row[] = [
  { label: 'Spawn a genial', href: '/spawn-flow', icon: 'genial' },
  { label: 'My genials', href: '/genial', icon: 'user' },
  { label: 'Saved', href: '/me/saved', icon: 'bookmark' },
  { label: 'Liked', href: '/me/liked', icon: 'heart' },
  { label: 'Following', href: '/me/following', icon: 'user' },
];

const PLANS: Row[] = [{ label: 'Plans and Sparks', href: '/plans', icon: 'spark' }];

const SETTINGS: Row[] = [
  { label: 'Blocked users', href: '/me/blocks', icon: 'close' },
  { label: 'My reports', href: '/me/reports', icon: 'flag' },
  { label: 'Moderation', href: '/me/restrictions', icon: 'flag' },
];

const ABOUT: Row[] = [...LEGAL, { label: 'About and legal', href: '/me/about', icon: 'info' }];

function Group({ title, rows }: { title?: string; rows: Row[] }) {
  return (
    <View style={styles.group}>
      {title ? (
        <Text variant="label" tone="secondary" accessibilityRole="header">
          {title}
        </Text>
      ) : null}
      <View style={styles.card}>
        {rows.map((row) => (
          <ListRow
            key={row.label}
            title={row.label}
            left={<Icon name={row.icon} size={20} color={colors.text.primary} />}
            onPress={() => ('url' in row ? openLegal(row.url) : router.push(row.href))}
          />
        ))}
      </View>
    </View>
  );
}

function SignedInMe() {
  const storedUser = useAuthStore(selectUser);
  const me = useMe();
  const user = me.data ?? storedUser;
  const accounts = useAuthStore(selectAccounts);
  const dismissed = useAuthStore((s) => s.dismissedReminders);
  const dismissReminder = useAuthStore((s) => s.dismissReminder);
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
  useRetapScrollToTop(scroll);

  return (
    <ScrollView
      ref={scroll}
      contentInsetAdjustmentBehavior="automatic"
      contentContainerStyle={styles.container}
      {...FORM_KEYBOARD}
    >
      {me.data?.confirmation_prompt && !dismissed.includes(me.data.id) ? (
        <ConfirmReminder onDismiss={() => dismissReminder(me.data.id)} />
      ) : null}
      {user ? <UsernameEditor username={user.username} /> : null}
      <Group rows={YOU} />
      <Group rows={PLANS} />
      {me.data ? (
        <AccountGroup
          address={me.data.email}
          confirmed={me.data.email_confirmed}
          hasPassword={me.data.has_password}
          consent={me.data.ai_consent}
        />
      ) : null}
      <Group title="Settings" rows={SETTINGS} />
      <Button title="Sign out" variant="secondary" onPress={() => void signOut()} />
      {accounts.length > 1 ? (
        <Button
          title="Sign out of all accounts"
          variant="secondary"
          onPress={() =>
            Alert.alert(
              'Sign out of all accounts?',
              `You will be signed out of ${accounts.length} accounts on this phone.`,
              [
                { text: 'Cancel', style: 'cancel' },
                { text: 'Sign out of all', style: 'destructive', onPress: () => void signOutAll() },
              ],
            )
          }
        />
      ) : null}
      <Group rows={ABOUT} />
    </ScrollView>
  );
}

/** Email (confirmed, or waiting on a code), and what changes it, then the password. */
function AccountGroup({
  address,
  confirmed,
  hasPassword,
  consent,
}: {
  address: string | null | undefined;
  confirmed: boolean;
  hasPassword: boolean;
  consent: AiConsent | null | undefined;
}) {
  const pending = usePendingEmail();
  const state = confirmed ? 'Confirmed' : 'Not confirmed yet';
  return (
    <View style={styles.group}>
      <Text variant="label" tone="secondary" accessibilityRole="header">
        Account
      </Text>
      <View style={styles.card}>
        {pending ? (
          <ListRow
            title="Email"
            subtitle={`Waiting for the code we sent to ${pending}`}
            left={<Icon name="info" size={20} color={colors.text.primary} />}
            right={<Text variant="bodyStrong">Resend</Text>}
            onPress={() =>
              router.push({ pathname: '/confirm-email', params: { email: pending, change: '1' } })
            }
          />
        ) : (
          <ListRow
            title="Email"
            subtitle={address ? `${address}\n${state}` : state}
            left={<Icon name="info" size={20} color={colors.text.primary} />}
            right={confirmed ? undefined : <Text variant="bodyStrong">Confirm now</Text>}
            onPress={confirmed ? undefined : () => router.push('/confirm-email')}
          />
        )}
        {/* An Apple account has no password: that part is left out, here and on the page. */}
        <ListRow
          title={hasPassword ? 'Manage email and password' : 'Manage email'}
          left={<Icon name="user" size={20} color={colors.text.primary} />}
          onPress={() => router.push('/manage-account')}
        />
        {/* A server that doesn't keep consents has nothing to withdraw. */}
        {consent !== undefined ? <AiConsentRow consent={consent} /> : null}
      </View>
    </View>
  );
}

/** What was agreed about AI providers, and the way to take it back. */
function AiConsentRow({ consent }: { consent: AiConsent | null }) {
  const withdraw = useWithdrawAiConsent();
  const ask = () =>
    Alert.alert(
      'Withdraw your AI consent?',
      'We’ll ask again before your next comment, nudge, spawn or voice note. What you already sent isn’t deleted.',
      [
        { text: 'Cancel', style: 'cancel' },
        { text: 'Withdraw', style: 'destructive', onPress: () => withdraw.mutate() },
      ],
    );
  return (
    <ListRow
      title="AI consent"
      subtitle={
        consent
          ? `Agreed on ${new Date(consent.agreed_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}`
          : 'Not given. We ask before you first write or speak to a genial.'
      }
      left={<Icon name="flag" size={20} color={colors.text.primary} />}
      right={consent ? <Text variant="bodyStrong">Withdraw</Text> : undefined}
      onPress={consent && !withdraw.isPending ? ask : undefined}
    />
  );
}

function UsernameEditor({ username }: { username: string }) {
  const update = useUpdateUsername();
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(username);

  if (!editing) {
    return (
      <View style={styles.profile}>
        <Avatar name={username} size={64} />
        {/* Tap the name to switch to another account, or add one. */}
        <Tap
          accessibilityRole="button"
          accessibilityLabel={`@${username}, switch account`}
          onPress={() => router.push('/accounts')}
          style={styles.profileText}
        >
          <View style={styles.nameRow}>
            <Text variant="title">@{username}</Text>
            <Icon name="chevron-down" size={18} color={colors.text.secondary} />
          </View>
        </Tap>
        <Button
          title="Edit"
          variant="secondary"
          onPress={() => {
            setValue(username);
            setEditing(true);
          }}
        />
      </View>
    );
  }

  return (
    <View style={styles.section}>
      <Text variant="label" tone="secondary">
        Username
      </Text>
      <UsernameField
        value={value}
        current={username}
        autoFocus
        onChangeText={(name) => {
          setValue(name);
          if (update.isError) update.reset();
        }}
        error={update.isError ? changeError(update.error) : null}
      />
      <View style={styles.editActions}>
        <Button title="Cancel" variant="secondary" onPress={() => setEditing(false)} />
        <Button
          title="Save"
          disabled={update.isPending || value === username || !isChoosableUsername(value)}
          onPress={() => update.mutate(value, { onSuccess: () => setEditing(false) })}
        />
      </View>
    </View>
  );
}

/** `409` says taken, without saying which look-alike took it; a `422` says why, in its own words. */
function changeError(error: unknown): string {
  if (error instanceof ApiError && error.code === 'username_taken') return USERNAME_TAKEN;
  return errorMessage(error);
}

const styles = StyleSheet.create({
  container: { padding: space.lg, gap: space.lg },
  profile: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  profileText: { flex: 1 },
  nameRow: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
  section: { gap: space.sm },
  editActions: { flexDirection: 'row', justifyContent: 'flex-end', gap: space.sm },
  group: { gap: space.sm },
  card: {
    borderRadius: radius.md,
    overflow: 'hidden',
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
});
