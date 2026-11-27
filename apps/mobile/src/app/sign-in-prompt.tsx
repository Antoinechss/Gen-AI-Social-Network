import { StyleSheet, Text, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';

import { signInPromptMessage, type GatedAction } from '@/auth/gating';
import { Button } from '@/components/ui';

/** Shown when an anonymous user tries a user-only action. */
export default function SignInPromptScreen() {
  const { action } = useLocalSearchParams<{ action?: GatedAction }>();
  return (
    <View style={styles.container}>
      <Text style={styles.title}>Create an account</Text>
      <Text style={styles.body}>
        {action ? signInPromptMessage(action) : 'Sign in to continue.'} Watching and sharing stay
        open to everyone.
      </Text>
      <Button title="Sign up or log in" onPress={() => router.replace('/auth')} />
      <Button title="Not now" variant="secondary" onPress={() => router.back()} />
    </View>
  );
}

const styles = StyleSheet.create({
  container: { padding: 24, gap: 12 },
  title: { fontSize: 18, fontWeight: '700' },
  body: { color: '#444' },
});
