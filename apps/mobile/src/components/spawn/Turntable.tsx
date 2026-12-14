import { useState } from 'react';
import { FlatList, StyleSheet, View, type NativeScrollEvent } from 'react-native';

import { Text } from '@/components/ui';
import { PageIndicator } from '@/components/PageIndicator';
import { ANGLES, type MyGenial } from '@/lib/spawn/myGenials';
import { space } from '@/theme';

import { LookImage } from './LookImage';

interface Face {
  label: string;
  uri?: string;
}

/**
 * What the pages show: the reference angles when the API serves them, else the profile picture
 * (one page), else labelled placeholders (a genial that only exists on this phone).
 */
export function facesOf(genial: Pick<MyGenial, 'angles' | 'avatar'>): Face[] {
  if (genial.angles.length > 0) return genial.angles.map((a) => ({ label: a.name, uri: a.uri }));
  if (genial.avatar) return [{ label: 'Profile picture', uri: genial.avatar }];
  return ANGLES.map((label) => ({ label }));
}

/**
 * The genial's look, swiped one angle at a time. A stand-in for the rotating 3D model that
 * comes later: keep `width` and the swipe, replace the pages.
 */
export function Turntable({
  genial,
  width,
}: {
  genial: Pick<MyGenial, 'angles' | 'avatar'>;
  width: number;
}) {
  const faces = facesOf(genial);
  const [page, setPage] = useState(0);
  const onEnd = ({ contentOffset }: NativeScrollEvent) =>
    setPage(Math.min(faces.length - 1, Math.max(0, Math.round(contentOffset.x / width))));
  return (
    <View style={styles.box}>
      <FlatList
        testID="turntable"
        data={faces}
        horizontal
        pagingEnabled
        nestedScrollEnabled
        showsHorizontalScrollIndicator={false}
        keyExtractor={(face) => face.label}
        getItemLayout={(_, index) => ({ length: width, offset: width * index, index })}
        onMomentumScrollEnd={({ nativeEvent }) => onEnd(nativeEvent)}
        renderItem={({ item }) => (
          <View style={[styles.page, { width }]}>
            <LookImage label={item.label} uri={item.uri} width={width - space.xl} />
          </View>
        )}
      />
      {faces.length > 1 ? (
        <View style={styles.under}>
          <PageIndicator page={page} count={faces.length} plain label="Angle" />
          <Text variant="small" tone="secondary">
            {faces[page]?.label}. Swipe to turn.
          </Text>
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { gap: space.sm },
  page: { alignItems: 'center' },
  under: { paddingHorizontal: space.lg, gap: space.xs },
});
