import { StyleSheet, View } from 'react-native';

import { colors, radius, space } from '@/theme';

/** Which image of a carousel is on screen. Squares: the AiDot is the only circle. */
export function PageIndicator({ page, count }: { page: number; count: number }) {
  return (
    <View style={styles.row} accessible accessibilityLabel={`Image ${page + 1} of ${count}`}>
      {Array.from({ length: count }, (_, index) => (
        <View
          key={index}
          testID={index === page ? 'page-current' : 'page-other'}
          style={[styles.mark, index === page && styles.current]}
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
  current: { width: 20, backgroundColor: colors.text.onMedia },
});
