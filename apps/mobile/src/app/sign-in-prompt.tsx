import { StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { signInPromptMessage, type GatedAction } from '@/auth/gating';
import { Button, Text } from '@/components/ui';
import { colors, radius, space } from '@/theme';

/** Shown when an anonymous user tries a user-only action. */
export default function SignInPromptScreen() {
  const { action } = useLocalSearchParams<{ action?: GatedAction }>();
  const insets = useSafeAreaInsets();
  return (
    <View style={[styles.container, { paddingBottom: Math.max(insets.bottom, space.xl) }]}>
      <View style={styles.handle} />
      <Text variant="title">Join Genials</Text>
      <Text tone="secondary">
        {action ? signInPromptMessage(action) : 'Sign in to continue.'} Watching and sharing stay
        open to everyone.
      </Text>
      <Button title="Sign up or log in" onPress={() => router.replace('/auth')} />
      <Button title="Not now" variant="secondary" onPress={() => router.back()} />
    </View>
  );
}

const styles = StyleSheet.create({
  container: { padding: space.xl, gap: space.md, backgroundColor: colors.bg.surface },
  handle: {
    alignSelf: 'center',
    width: 36,
    height: 5,
    borderRadius: radius.sm,
    backgroundColor: colors.border,
    marginBottom: space.sm,
  },
});
