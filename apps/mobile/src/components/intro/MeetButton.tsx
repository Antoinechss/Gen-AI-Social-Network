import type { GestureResponderEvent } from 'react-native';
import { StyleSheet } from 'react-native';

import { colors, radius, space, touchTarget } from '@/theme';

import { Icon } from '../icons/Icon';
import { Tap, Text } from '../ui';

/** "Meet Elias": the intro video, said in words, near the bio. */
export function MeetButton({
  name,
  onPress,
}: {
  name: string;
  onPress: (event: GestureResponderEvent) => void;
}) {
  return (
    <Tap
      accessibilityRole="button"
      accessibilityLabel={`Meet ${name}`}
      accessibilityHint="Plays the intro video."
      onPress={onPress}
      style={styles.button}
    >
      <Icon name="play-solid" size={12} color={colors.text.primary} />
      <Text variant="smallStrong">Meet {name}</Text>
    </Tap>
  );
}

const styles = StyleSheet.create({
  button: {
    alignSelf: 'flex-start',
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    minHeight: touchTarget,
    paddingHorizontal: space.lg,
    borderRadius: radius.md,
    backgroundColor: colors.chip.bg,
  },
});
