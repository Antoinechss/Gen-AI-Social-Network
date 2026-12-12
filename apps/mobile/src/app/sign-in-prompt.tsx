import { StyleSheet, View } from 'react-native';
import { router } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { JoinShow } from '@/components/JoinShow';
import { Button } from '@/components/ui';
import { colors, radius, sheetGrabber, space } from '@/theme';

/** Shown when an anonymous user tries a user-only action. */
export default function SignInPromptScreen() {
  const insets = useSafeAreaInsets();
  return (
    <View style={[styles.container, { paddingBottom: Math.max(insets.bottom, space.xl) }]}>
      <View style={styles.handle} />
      <JoinShow fill={false} navigate="replace">
        <Button title="Not now" variant="secondary" onPress={() => router.back()} />
      </JoinShow>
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
});
