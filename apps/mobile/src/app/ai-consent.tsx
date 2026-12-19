import { useEffect } from 'react';
import { StyleSheet, View } from 'react-native';
import { router } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Button, Text } from '@/components/ui';
import { AI_CONSENT_TEXT, agreeAiConsent, dropHeld } from '@/lib/aiConsent';
import { colors, radius, sheetGrabber, space } from '@/theme';

/** Asked once, before the first comment, nudge, spawn or voice note (`useAiConsent`). */
export default function AiConsentScreen() {
  const insets = useSafeAreaInsets();
  // Swiped away is "Not now".
  useEffect(() => dropHeld, []);
  const agree = () => {
    const run = agreeAiConsent();
    router.back();
    run?.();
  };
  return (
    <View style={[styles.container, { paddingBottom: Math.max(insets.bottom, space.xl) }]}>
      <View style={styles.handle} />
      <View style={styles.body}>
        <Text variant="title" accessibilityRole="header" style={styles.center}>
          Before you go on
        </Text>
        <Text style={styles.center}>{AI_CONSENT_TEXT}</Text>
        <Button title="Agree" onPress={agree} />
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
