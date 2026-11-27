import { useState } from 'react';
import { Alert, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { router, type Href } from 'expo-router';

import { errorMessage } from '@/api/errors';
import { useDeleteAccount, useMe, useUpdateUsername } from '@/api/hooks/me';
import { signOut } from '@/auth/session';
import { selectUser, useAuthStore } from '@/auth/store';
import { Button, Centered, colors } from '@/components/ui';

export default function MeScreen() {
  const storedUser = useAuthStore(selectUser);
  if (!storedUser) return <AnonymousMe />;
  return <SignedInMe />;
}

function AnonymousMe() {
  return (
    <Centered>
      <Text style={styles.muted}>You’re watching anonymously.</Text>
      <Button title="Sign up or log in" onPress={() => router.push('/auth')} />
    </Centered>
  );
}

const LINKS: { label: string; href: Href }[] = [
  { label: 'Saved', href: '/me/saved' },
  { label: 'Liked', href: '/me/liked' },
  { label: 'Following', href: '/me/following' },
  { label: 'Blocked users', href: '/me/blocks' },
];

function SignedInMe() {
  const storedUser = useAuthStore(selectUser);
  const me = useMe();
  const user = me.data ?? storedUser;
  const deleteAccount = useDeleteAccount();

  return (
    <ScrollView contentContainerStyle={styles.container}>
      {user ? <UsernameEditor username={user.username} /> : null}

      <View style={styles.section}>
        {LINKS.map((link) => (
          <Pressable
            key={link.label}
            accessibilityRole="link"
            style={styles.row}
            onPress={() => router.push(link.href)}
          >
            <Text>{link.label}</Text>
            <Text style={styles.muted}>›</Text>
          </Pressable>
        ))}
      </View>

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
      <View style={styles.usernameRow}>
        <Text style={styles.username}>@{username}</Text>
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
      <TextInput
        style={styles.input}
        value={value}
        onChangeText={setValue}
        autoCapitalize="none"
        autoCorrect={false}
      />
      {update.isError ? <Text style={styles.error}>{errorMessage(update.error)}</Text> : null}
      <View style={styles.usernameRow}>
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
  container: { padding: 16, gap: 16 },
  section: { gap: 8 },
  row: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    paddingVertical: 14,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
  usernameRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 8,
  },
  username: { fontSize: 20, fontWeight: '700' },
  input: {
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    borderRadius: 6,
    padding: 12,
  },
  muted: { color: colors.muted },
  error: { color: colors.danger },
});
