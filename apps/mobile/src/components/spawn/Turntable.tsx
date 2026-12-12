import { useState } from 'react';
import { FlatList, StyleSheet, View, type NativeScrollEvent } from 'react-native';

import { Text } from '@/components/ui';
import { PageIndicator } from '@/components/PageIndicator';
import { ANGLES } from '@/lib/spawn/myGenials';
import { space } from '@/theme';

import { LookImage } from './LookImage';

/**
 * The genial's look from its reference angles, swiped one by one. A stand-in for the rotating
 * 3D model that comes later: keep `width` and the swipe, replace the pages.
 */
export function Turntable({ genialId, width }: { genialId: string; width: number }) {
  const [page, setPage] = useState(0);
  const onEnd = ({ contentOffset }: NativeScrollEvent) =>
    setPage(Math.min(ANGLES.length - 1, Math.max(0, Math.round(contentOffset.x / width))));
  return (
    <View style={styles.box}>
      <FlatList
        testID="turntable"
        data={ANGLES}
        horizontal
        pagingEnabled
        nestedScrollEnabled
        showsHorizontalScrollIndicator={false}
        keyExtractor={(angle) => angle}
        getItemLayout={(_, index) => ({ length: width, offset: width * index, index })}
        onMomentumScrollEnd={({ nativeEvent }) => onEnd(nativeEvent)}
        renderItem={({ item }) => (
          <View style={[styles.page, { width }]}>
            <LookImage look={{ id: `${genialId}-${item}`, label: item }} width={width - space.xl} />
          </View>
        )}
      />
      <View style={styles.under}>
        <PageIndicator page={page} count={ANGLES.length} plain label="Angle" />
        <Text variant="small" tone="secondary">
          {ANGLES[page]}. Swipe to turn.
        </Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  box: { gap: space.sm },
  page: { alignItems: 'center' },
  under: { paddingHorizontal: space.lg, gap: space.xs },
});
