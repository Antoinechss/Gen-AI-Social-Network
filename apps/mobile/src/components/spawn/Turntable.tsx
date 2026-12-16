import { useRef, useState, type ComponentRef } from 'react';
import { ScrollView, StyleSheet, View, type NativeScrollEvent } from 'react-native';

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
 * The genial's pictures as one horizontal carousel: swipe left and right, one picture at a time,
 * with a dot for each and the name of the one on screen under them. A tap opens the picture full
 * screen, where the others are a swipe away too; going back finds the carousel on the picture the
 * viewer ended on. A plain paging scroll view, not a list: there are a handful of pages, and each
 * keeps its own place and its own picture whatever the links around it do.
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
  const scroller = useRef<ComponentRef<typeof ScrollView>>(null);
  // The picture opened full screen, with the others to swipe to (only the ones that exist).
  const [viewing, setViewing] = useState<number | null>(null);
  const drawn = faces.flatMap((face) => (face.uri ? [{ ...face, uri: face.uri }] : []));
  // However the pictures change (new links, fewer of them), the page stays within them.
  const at = Math.min(page, Math.max(0, faces.length - 1));
  const onEnd = ({ contentOffset }: NativeScrollEvent) =>
    setPage(Math.min(faces.length - 1, Math.max(0, Math.round(contentOffset.x / width))));
  // The viewer moved to another picture: the carousel is there when it closes.
  const follow = (index: number) => {
    const label = drawn[index]?.label;
    const to = faces.findIndex((face) => face.label === label);
    if (to < 0) return;
    setPage(to);
    scroller.current?.scrollTo({ x: to * width, y: 0, animated: false });
  };
  return (
    <View style={styles.box}>
      <ScrollView
        ref={scroller}
        testID="turntable"
        horizontal
        pagingEnabled
        nestedScrollEnabled
        showsHorizontalScrollIndicator={false}
        style={{ width }}
        onMomentumScrollEnd={({ nativeEvent }) => onEnd(nativeEvent)}
      >
        {faces.map((face) => (
          <View key={face.label} style={[styles.page, { width }]}>
            {face.uri ? (
              <Tap
                accessibilityRole="button"
                accessibilityLabel={`${face.label}, open full screen`}
                onPress={() => setViewing(drawn.findIndex((other) => other.label === face.label))}
                pressedOpacity={0.85}
              >
                <LookImage
                  label={face.label}
                  uri={face.uri}
                  width={width - space.xl}
                  fit
                  private={face.private ?? false}
                />
              </Tap>
            ) : (
              <LookImage label={face.label} width={width - space.xl} />
            )}
          </View>
        ))}
      </ScrollView>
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
          onIndexChange={follow}
          onClose={() => setViewing(null)}
        />
      ) : null}
      {faces.length > 1 ? (
        <View style={styles.under}>
          <PageIndicator page={at} count={faces.length} plain label="Angle" />
          <Text variant="small" tone="secondary">
            {faces[at]?.label}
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
