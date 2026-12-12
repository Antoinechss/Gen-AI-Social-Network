import { StyleSheet, View } from 'react-native';

import { Icon } from '@/components/icons/Icon';
import { Text } from '@/components/ui';
import type { LookCandidate } from '@/lib/spawn/mock';
import { colors, radius, space } from '@/theme';

/**
 * A candidate look. Until the pipeline returns real pictures it is a labelled placeholder;
 * swap the body for an Image and keep the box.
 */
export function LookImage({ look, width }: { look: LookCandidate; width?: number }) {
  return (
    <View
      testID={`look-${look.id}`}
      style={[styles.box, width ? { width, height: width * 1.25 } : styles.fill]}
    >
      <Icon name="sparkles" size={32} color={colors.text.secondary} />
      <Text variant="small" tone="secondary">
        {look.label}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    borderRadius: radius.lg,
    backgroundColor: colors.chip.bg,
    alignItems: 'center',
    justifyContent: 'center',
    gap: space.sm,
  },
  fill: { flex: 1, aspectRatio: 0.8 },
});
