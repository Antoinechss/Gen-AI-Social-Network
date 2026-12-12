import { StyleSheet, View } from 'react-native';

import { colors, radius, space } from '@/theme';

/** Which image of a carousel is on screen. Squares: the AiDot is the only circle. */
export function PageIndicator({
  page,
  count,
  plain = false,
  label = 'Image',
}: {
  page: number;
  count: number;
  /** Ink on a light screen, instead of white over media. */
  plain?: boolean;
  label?: string;
}) {
  return (
    <View style={styles.row} accessible accessibilityLabel={`${label} ${page + 1} of ${count}`}>
      {Array.from({ length: count }, (_, index) => (
        <View
          key={index}
          testID={index === page ? 'page-current' : 'page-other'}
          style={[
            styles.mark,
            plain && styles.markPlain,
            index === page && (plain ? styles.currentPlain : styles.current),
          ]}
        />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', gap: space.xs, alignSelf: 'flex-start' },
  mark: {
    width: 8,
    height: 4,
    borderRadius: radius.sm,
    backgroundColor: colors.mediaChip.border,
  },
  markPlain: { backgroundColor: colors.border },
  currentPlain: { width: 20, backgroundColor: colors.ink },
  current: { width: 20, backgroundColor: colors.text.onMedia },
});
