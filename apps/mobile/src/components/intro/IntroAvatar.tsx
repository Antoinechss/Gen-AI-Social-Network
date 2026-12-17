import type { ComponentRef, Ref } from 'react';
import { StyleSheet, View } from 'react-native';

import { haptic } from '@/lib/haptics';
import { useIntroWatched } from '@/lib/intro/watched';
import { colors, radius, space } from '@/theme';

import { GradientView } from '../brand/GradientView';
import { Icon } from '../icons/Icon';
import { Avatar, avatarRadius, Tap } from '../ui';

type ViewElement = ComponentRef<typeof View>;

/** The ring's line, and the gap between it and the picture. */
const RING = 3;
const BADGE = 26;

/**
 * The profile picture of a genial that has an intro: a ring around it (the brand gradient, grey
 * once watched) and a small play mark. A tap plays the intro; a long press shows the picture.
 */
export function IntroAvatar({
  uri,
  name,
  size,
  postId,
  onPlay,
  onPicture,
  viewRef,
}: {
  uri: string;
  name: string;
  /** The whole square, ring included. */
  size: number;
  postId: string;
  onPlay: () => void;
  onPicture: () => void;
  /** The square on screen, measured to grow the intro from. */
  viewRef: Ref<ViewElement>;
}) {
  const watched = useIntroWatched(postId);
  const picture = size - RING * 4;
  const inner = avatarRadius(picture) + RING;
  const longPress = () => {
    haptic.select();
    onPicture();
  };
  const content = (
    <View style={[styles.gap, { borderRadius: inner }]}>
      <Avatar uri={uri} name={name} size={picture} />
    </View>
  );
  return (
    // Measured to grow the intro from: the view must exist on Android too.
    <View ref={viewRef} collapsable={false}>
      <Tap
        accessibilityRole="button"
        accessibilityLabel={`Play ${name}'s intro video${watched ? ', watched' : ''}`}
        accessibilityHint="Long press to see the whole picture."
        accessibilityActions={[{ name: 'longpress', label: 'See the whole picture' }]}
        onAccessibilityAction={({ nativeEvent }) => {
          if (nativeEvent.actionName === 'longpress') onPicture();
        }}
        onPress={onPlay}
        onLongPress={longPress}
      >
        {watched === false ? (
          <GradientView
            testID="intro-ring-new"
            style={[styles.ring, { borderRadius: inner + RING }]}
          >
            {content}
          </GradientView>
        ) : (
          // Grey once watched, and nothing until that is known: no flash of colour.
          <View
            testID={watched ? 'intro-ring-watched' : 'intro-ring-unknown'}
            style={[styles.ring, { borderRadius: inner + RING }, watched ? styles.seen : undefined]}
          >
            {content}
          </View>
        )}
        <View style={styles.badge} testID="intro-play-mark">
          <Icon name="play-solid" size={12} color={colors.text.onInk} />
        </View>
      </Tap>
    </View>
  );
}

const styles = StyleSheet.create({
  ring: { padding: RING },
  seen: { backgroundColor: colors.placeholder },
  gap: { padding: RING, backgroundColor: colors.bg.base },
  badge: {
    position: 'absolute',
    right: -space.xxs,
    bottom: -space.xxs,
    width: BADGE,
    height: BADGE,
    borderRadius: radius.sm + space.xxs,
    borderWidth: space.xxs,
    borderColor: colors.bg.base,
    backgroundColor: colors.ink,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
