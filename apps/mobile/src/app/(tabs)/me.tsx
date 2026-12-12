import { useState } from 'react';
import { Alert, ScrollView, StyleSheet, View } from 'react-native';
import { router, type Href } from 'expo-router';

import { errorMessage } from '@/api/errors';
import { useDeleteAccount, useMe, useUpdateUsername } from '@/api/hooks/me';
import { useSpawnAvailable } from '@/api/hooks/suggestions';
import { signOut } from '@/auth/session';
import { selectUser, useAuthStore } from '@/auth/store';
import type { IconName } from '@/components/icons/Icon';
import { Icon } from '@/components/icons/Icon';
import { DevResetOnboarding } from '@/components/DevResetOnboarding';
import { JoinShow } from '@/components/JoinShow';
import { Avatar, Button, ListRow, Text, TextField } from '@/components/ui';
import { colors, radius, space } from '@/theme';

export default function MeScreen() {
  const storedUser = useAuthStore(selectUser);
  if (!storedUser) return <AnonymousMe />;
  return <SignedInMe />;
}

function AnonymousMe() {
  return (
    <JoinShow>
      {ABOUT.map((link) => (
        <Button
          key={link.label}
          title={link.label}
          variant="secondary"
          onPress={() => router.push(link.href)}
        />
      ))}
      <DevResetOnboarding />
    </JoinShow>
  );
}

const ABOUT: { label: string; href: Href; icon: IconName }[] = [
  { label: 'Terms and privacy', href: '/legal/terms', icon: 'flag' },
  { label: 'Contact', href: '/legal/contact', icon: 'user' },
];

const SUGGESTIONS = 'My suggestions';

const LINKS: { label: string; href: Href; icon: IconName }[] = [
  { label: 'Plans and Sparks', href: '/plans', icon: 'ticket' },
  { label: 'Saved', href: '/me/saved', icon: 'bookmark' },
  { label: 'Liked', href: '/me/liked', icon: 'heart' },
  { label: 'Following', href: '/me/following', icon: 'user' },
  { label: SUGGESTIONS, href: '/me/suggestions', icon: 'sparkles' },
  { label: 'Blocked users', href: '/me/blocks', icon: 'close' },
  { label: 'My reports', href: '/me/reports', icon: 'flag' },
  { label: 'Moderation', href: '/me/restrictions', icon: 'flag' },
];

function SignedInMe() {
  const storedUser = useAuthStore(selectUser);
  const me = useMe();
  const user = me.data ?? storedUser;
  const deleteAccount = useDeleteAccount();
  const canSpawn = useSpawnAvailable();
  const links = LINKS.filter((link) => canSpawn || link.label !== SUGGESTIONS);

  return (
    <ScrollView contentContainerStyle={styles.container}>
      {user ? <UsernameEditor username={user.username} /> : null}

      <View style={styles.card}>
        {[...links, ...ABOUT].map((link) => (
          <ListRow
            key={link.label}
            title={link.label}
            left={<Icon name={link.icon} size={20} color={colors.text.primary} />}
            onPress={() => router.push(link.href)}
          />
        ))}
      </View>

      <DevResetOnboarding />
      <Button title="Log out" variant="secondary" onPress={() => void signOut()} />
      <Button
        title="Delete account"
        variant="danger"
        disabled={deleteAccount.isPending}
        onPress={() =>
          Alert.alert(
            'Delete your account?',
            'Your account, reactions, saves, follows and comments will be erased. This can’t be undone.',
            [
              { text: 'Cancel', style: 'cancel' },
              { text: 'Delete', style: 'destructive', onPress: () => deleteAccount.mutate() },
            ],
          )
        }
      />
    </ScrollView>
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
        <View style={styles.profileText}>
          <Text variant="title">@{username}</Text>
        </View>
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
      <TextField
        value={value}
        onChangeText={setValue}
        autoCapitalize="none"
        autoCorrect={false}
        accessibilityLabel="Username"
      />
      {update.isError ? (
        <Text variant="small" tone="danger">
          {errorMessage(update.error)}
        </Text>
      ) : null}
      <View style={styles.editActions}>
        <Button title="Cancel" variant="secondary" onPress={() => setEditing(false)} />
        <Button
          title="Save"
          disabled={update.isPending || value.trim() === username}
          onPress={() => update.mutate(value.trim(), { onSuccess: () => setEditing(false) })}
        />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { padding: space.lg, gap: space.lg },
  profile: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  profileText: { flex: 1 },
  section: { gap: space.sm },
  editActions: { flexDirection: 'row', justifyContent: 'flex-end', gap: space.sm },
  card: {
    borderRadius: radius.md,
    overflow: 'hidden',
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
});
