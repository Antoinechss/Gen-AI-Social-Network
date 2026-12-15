import { useState } from 'react';
import { FlatList, StyleSheet, View, type NativeScrollEvent } from 'react-native';

import { ImageViewer } from '@/components/ImageViewer';
import { Tap, Text } from '@/components/ui';
import { PageIndicator } from '@/components/PageIndicator';
import { ANGLES, type MyGenial } from '@/lib/spawn/myGenials';
import { space } from '@/theme';

import { LookImage } from './LookImage';

interface Face {
  label: string;
  uri?: string;
  /** A short-lived link the API made for its owner, not a public address. */
  private?: boolean;
}

/**
 * What the pages show: the reference angles when the API serves them, else the profile picture
 * (one page), else labelled placeholders (a genial that only exists on this phone).
 */
export function facesOf(genial: Pick<MyGenial, 'angles' | 'avatar'>): Face[] {
  if (genial.angles.length > 0) {
    return genial.angles.map((a) => ({ label: a.name, uri: a.uri, private: true }));
  }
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
  // The picture opened full screen, with the others to swipe to (only the ones that exist).
  const [viewing, setViewing] = useState<number | null>(null);
  const drawn = faces.flatMap((face) => (face.uri ? [{ ...face, uri: face.uri }] : []));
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
            {item.uri ? (
              <Tap
                accessibilityRole="button"
                accessibilityLabel={`${item.label}, open full screen`}
                onPress={() => setViewing(drawn.findIndex((face) => face.label === item.label))}
                pressedOpacity={0.85}
              >
                <LookImage label={item.label} uri={item.uri} width={width - space.xl} fit />
              </Tap>
            ) : (
              <LookImage label={item.label} width={width - space.xl} />
            )}
          </View>
        )}
      />
      {viewing !== null && drawn.length > 0 ? (
        <ImageViewer
          testID="turntable-viewer"
          images={drawn.map((face) => ({
            id: face.label,
            url: face.uri,
            label: face.label,
            private: face.private,
          }))}
          start={Math.max(0, viewing)}
          title={(index, total) => `${drawn[index]?.label ?? 'Angle'}, ${index + 1} of ${total}`}
          onClose={() => setViewing(null)}
        />
      ) : null}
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
