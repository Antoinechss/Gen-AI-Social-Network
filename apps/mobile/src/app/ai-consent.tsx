import { useEffect, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { router } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useGiveAiConsent } from '@/api/hooks/me';
import { errorMessage } from '@/api/errors';
import { Button, Text } from '@/components/ui';
import { AI_CONSENT_TEXT, agreeAiConsent, dropHeld } from '@/lib/aiConsent';
import { colors, radius, sheetGrabber, space } from '@/theme';

/** Asked before the first comment, nudge, spawn or voice note (`useAiConsent`). */
export default function AiConsentScreen() {
  const insets = useSafeAreaInsets();
  const give = useGiveAiConsent();
  const [failed, setFailed] = useState<string | null>(null);
  // Swiped away is "Not now".
  useEffect(() => dropHeld, []);
  const agree = async () => {
    setFailed(null);
    try {
      await give.mutateAsync();
    } catch (error) {
      // Not saved is not agreed: nothing runs, and they can try again.
      setFailed(errorMessage(error));
      return;
    }
    // Swiped away while it was being saved: nothing is waiting any more.
    const run = agreeAiConsent();
    if (!run) return;
    router.back();
    run();
  };
  return (
    <View style={[styles.container, { paddingBottom: Math.max(insets.bottom, space.xl) }]}>
      <View style={styles.handle} />
      <View style={styles.body}>
        <Text variant="title" accessibilityRole="header" style={styles.center}>
          Before you go on
        </Text>
        <Text style={styles.center}>{AI_CONSENT_TEXT}</Text>
        {failed ? (
          <Text variant="small" tone="danger" accessibilityRole="alert" style={styles.center}>
            We couldn’t save that. {failed}
          </Text>
        ) : null}
        <Button title="Agree" disabled={give.isPending} onPress={() => void agree()} />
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
