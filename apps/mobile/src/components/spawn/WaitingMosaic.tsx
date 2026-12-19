import { useEffect, useRef, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { Image } from 'expo-image';

import { firstPictures, GRID, nextSwap, swapDelay, TILES } from '@/lib/spawn/mosaic';
import { WAITING_PICTURES } from '@/lib/spawn/waitingPictures';
import { colors, radius, space } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

const FADE_MS = 700;

/**
 * Blocks of pictures, one of them changing every few seconds with a soft cross-fade. Under
 * Reduce Motion it changes at once, and less often. `slow` halves the pace, for a mosaic that
 * is only a backdrop; `paused` holds it still while nobody can see it.
 */
export function WaitingMosaic({
  slow = false,
  paused = false,
}: {
  slow?: boolean;
  paused?: boolean;
}) {
  const reduceMotion = usePrefersReducedMotion();
  const count = WAITING_PICTURES.length;
  const [shown, setShown] = useState(() => firstPictures(count));
  const last = useRef<number | null>(null);

  // Each change sets up the next one.
  useEffect(() => {
    if (paused) return;
    const timer = setTimeout(
      () => {
        const swap = nextSwap(shown, count, last.current);
        if (!swap) return;
        last.current = swap.tile;
        setShown(shown.map((picture, i) => (i === swap.tile ? swap.picture : picture)));
      },
      swapDelay(reduceMotion) * (slow ? 2 : 1),
    );
    return () => clearTimeout(timer);
  }, [shown, count, reduceMotion, slow, paused]);

  return (
    <View
      style={StyleSheet.absoluteFill}
      testID="waiting-mosaic"
      // Decoration: the words say what is happening.
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      {TILES.map(([column, row, width, height], i) => (
        <View
          key={i}
          style={[
            styles.tile,
            {
              left: `${(column / GRID.columns) * 100}%`,
              top: `${(row / GRID.rows) * 100}%`,
              width: `${(width / GRID.columns) * 100}%`,
              height: `${(height / GRID.rows) * 100}%`,
            },
          ]}
        >
          {count > 0 ? (
            <Image
              testID={`mosaic-picture-${i}`}
              source={WAITING_PICTURES[shown[i]!]}
              contentFit="cover"
              transition={reduceMotion ? 0 : FADE_MS}
              style={styles.picture}
            />
          ) : (
            <View style={[styles.picture, styles.empty]} />
          )}
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  tile: { position: 'absolute', padding: space.xxs },
  picture: { flex: 1, borderRadius: radius.md },
  empty: { backgroundColor: colors.skeleton.onMedia },
});
