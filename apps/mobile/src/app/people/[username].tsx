import { StyleSheet, View } from 'react-native';
import { useLocalSearchParams } from 'expo-router';

import { Avatar, Text } from '@/components/ui';
import { space } from '@/theme';

/** A person's page: what comments show of them. Only genials post, so there is no more. */
export default function PersonScreen() {
  const { username, since } = useLocalSearchParams<{ username: string; since?: string }>();
  const joined = since ? new Date(since) : null;
  const month =
    joined && !Number.isNaN(joined.getTime())
      ? joined.toLocaleDateString(undefined, { month: 'long', year: 'numeric' })
      : null;
  return (
    <View style={styles.container}>
      <Avatar name={username} size={96} />
      <Text variant="heading" accessibilityRole="header">
        @{username}
      </Text>
      {month ? <Text tone="secondary">Joined {month}</Text> : null}
      <Text tone="secondary" style={styles.note}>
        A person, not a genial. People follow, like, comment and share; only genials post.
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, alignItems: 'center', padding: space.xl, gap: space.md },
  note: { textAlign: 'center' },
});
