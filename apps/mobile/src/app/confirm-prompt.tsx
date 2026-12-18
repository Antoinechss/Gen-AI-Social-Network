import { StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { confirmTitle, type ConfirmAction } from '@/auth/confirmPrompt';
import { Button, Text } from '@/components/ui';
import { colors, radius, sheetGrabber, space } from '@/theme';

/**
 * Shown when a new account that has not confirmed its email tries to comment, nudge or spawn:
 * says what to do, and leads to the code screen, which brings the reader back here. Browsing,
 * liking, following and saving were never refused.
 */
export default function ConfirmPromptScreen() {
  const insets = useSafeAreaInsets();
  const { action } = useLocalSearchParams<{ action?: ConfirmAction }>();
  return (
    <View style={[styles.container, { paddingBottom: Math.max(insets.bottom, space.xl) }]}>
      <View style={styles.handle} />
      <View style={styles.body}>
        <Text variant="title" accessibilityRole="header" style={styles.center}>
          {confirmTitle(action ?? 'other')}
        </Text>
        <Text tone="secondary" style={styles.center}>
          Type the 6-digit code we emailed you. It only takes a moment.
        </Text>
        <Button title="Confirm email" onPress={() => router.replace('/confirm-email')} />
        <Button title="Not now" variant="secondary" onPress={() => router.back()} />
      </View>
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
  body: { padding: space.xl, gap: space.md },
  center: { textAlign: 'center' },
});
