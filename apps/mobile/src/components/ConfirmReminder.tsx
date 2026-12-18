import { StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import { colors, radius, space } from '@/theme';

import { Icon } from './icons/Icon';
import { IconButton, Tap, Text } from './ui';

/**
 * The reminder at the top of My account for an account that still has to confirm its email.
 * Tapping it opens the code screen; the ✕ puts it away until the app is closed. Never a modal,
 * never a block: nothing is refused for an account that only gets this.
 */
export function ConfirmReminder({ onDismiss }: { onDismiss: () => void }) {
  return (
    <View style={styles.box}>
      <Tap
        accessibilityRole="button"
        accessibilityLabel="Confirm your email"
        accessibilityHint="Opens the screen where you type the code we emailed you"
        onPress={() => router.push('/confirm-email')}
        style={styles.main}
      >
        <Icon name="info" size={20} color={colors.text.primary} />
        <View style={styles.text}>
          <Text variant="bodyStrong">Confirm your email</Text>
          <Text variant="small" tone="secondary">
            Type the code we sent you. It takes a moment.
          </Text>
        </View>
      </Tap>
      <IconButton icon="close" size={18} label="Dismiss" onPress={onDismiss} />
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    flexDirection: 'row',
    alignItems: 'center',
    borderRadius: radius.md,
    backgroundColor: colors.fieldFill,
    paddingLeft: space.md,
  },
  main: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    paddingVertical: space.md,
  },
  text: { flex: 1 },
});
