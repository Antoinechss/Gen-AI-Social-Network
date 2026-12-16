import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { Icon } from '@/components/icons/Icon';
import { Photo } from '@/components/Photo';
import { Text } from '@/components/ui';
import { colors, radius, space } from '@/theme';

/** The shape a picture is assumed to have until it has loaded: a portrait, as the looks are. */
const DEFAULT_RATIO = 0.8;
/** The narrowest and widest a frame follows its picture to: nothing is ever cropped, but a
 * freak picture doesn't make a sliver or a banner either. */
const MIN_RATIO = 0.5;
const MAX_RATIO = 1.6;

/** Width over height for a frame around a picture of this size. */
export function frameRatio(width: number, height: number): number {
  if (!(width > 0) || !(height > 0)) return DEFAULT_RATIO;
  return Math.min(MAX_RATIO, Math.max(MIN_RATIO, width / height));
}

/**
 * A look: the picture the API linked (a link that works for 10 minutes). The tile keeps its
 * shape while the picture loads. Without a picture (the reference angles, until the pipeline
 * makes them) it stays a labelled placeholder.
 */
export function LookImage({
  uri,
  label,
  width,
  fit = false,
  private: isPrivate = true,
}: {
  uri?: string;
  /** What a screen reader says, and the placeholder shows: "Look 1", an angle, a name. */
  label: string;
  width?: number;
  /** The frame takes the picture's own shape once it has loaded, and shows all of it. */
  fit?: boolean;
  /** A short-lived private link (the default: a look): kept in memory only. False for a public address. */
  private?: boolean;
}) {
  const [ratio, setRatio] = useState(DEFAULT_RATIO);
  // A frame of a given width is as tall as the picture needs; the tiles of the pick screen
  // keep one shape and fill it.
  const height = width ? (fit ? width / ratio : width * 1.25) : undefined;
  return (
    <View style={[styles.box, width ? { width, height } : styles.fill]}>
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
          private={isPrivate}
          fit={fit ? 'contain' : 'cover'}
          onLoad={
            fit ? ({ source }) => setRatio(frameRatio(source.width, source.height)) : undefined
          }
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
