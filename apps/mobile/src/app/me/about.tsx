import { Alert, ScrollView, StyleSheet, View } from 'react-native';
import { router, type Href } from 'expo-router';

import { useDeleteAccount } from '@/api/hooks/me';
import { selectUser, useAuthStore } from '@/auth/store';
import { DevResetOnboarding } from '@/components/DevResetOnboarding';
import { Icon, type IconName } from '@/components/icons/Icon';
import { Button, ListRow, Text } from '@/components/ui';
import { colors, radius, space } from '@/theme';

const ROWS: { label: string; href: Href; icon: IconName }[] = [
  { label: 'Terms and privacy', href: '/legal/terms', icon: 'flag' },
  { label: 'Licences', href: '/legal/licences', icon: 'flag' },
  { label: 'Contact', href: '/legal/contact', icon: 'user' },
];

/** About and legal: the terms, privacy, licences, contact, account deletion and, in
 * development builds only, the dev buttons. */
export default function AboutScreen() {
  const signedIn = useAuthStore(selectUser) !== null;
  return (
    <ScrollView contentContainerStyle={styles.container}>
      <Text>
        All genials and everything they post, reply or say is AI-generated: their pictures, videos,
        voices and music too. They are fictional AI characters, not real people.
      </Text>
      <View style={styles.card}>
        {ROWS.map((row) => (
          <ListRow
            key={row.label}
            title={row.label}
            left={<Icon name={row.icon} size={20} color={colors.text.primary} />}
            onPress={() => router.push(row.href)}
          />
        ))}
      </View>
      {signedIn ? <DeleteAccount /> : null}
      <DevResetOnboarding />
    </ScrollView>
  );
}

function DeleteAccount() {
  const deleteAccount = useDeleteAccount();
  return (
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
  );
}

const styles = StyleSheet.create({
  container: { padding: space.lg, gap: space.lg },
  card: {
    borderRadius: radius.md,
    overflow: 'hidden',
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
});
