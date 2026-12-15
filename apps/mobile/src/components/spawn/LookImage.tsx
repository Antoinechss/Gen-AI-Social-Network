import { StyleSheet, View } from 'react-native';

import { Icon } from '@/components/icons/Icon';
import { Photo } from '@/components/Photo';
import { Text } from '@/components/ui';
import { colors, radius, space } from '@/theme';

/**
 * A look: the picture the API linked (a link that works for 10 minutes). The tile keeps its
 * shape while the picture loads. Without a picture (the reference angles, until the pipeline
 * makes them) it stays a labelled placeholder.
 */
export function LookImage({
  uri,
  label,
  width,
}: {
  uri?: string;
  /** What a screen reader says, and the placeholder shows: "Look 1", an angle, a name. */
  label: string;
  width?: number;
}) {
  return (
    <View style={[styles.box, width ? { width, height: width * 1.25 } : styles.fill]}>
      <View style={[StyleSheet.absoluteFill, styles.placeholder]}>
        <Icon name="genial" size={32} color={colors.text.secondary} />
        {uri ? null : (
          <Text variant="small" tone="secondary">
            {label}
          </Text>
        )}
      </View>
      {uri ? (
        <Photo
          testID={`look-image-${label}`}
          accessible
          accessibilityRole="image"
          accessibilityLabel={label}
          uri={uri}
          private
          style={StyleSheet.absoluteFill}
        />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    borderRadius: radius.lg,
    backgroundColor: colors.chip.bg,
    overflow: 'hidden',
  },
  fill: { flex: 1, aspectRatio: 0.8 },
  placeholder: { alignItems: 'center', justifyContent: 'center', gap: space.sm },
});
