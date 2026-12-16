import { StyleSheet, View, useWindowDimensions } from 'react-native';
import Animated, { FadeIn, FadeOut, ZoomIn } from 'react-native-reanimated';

import { usePreview, ratioOf } from '@/lib/preview';
import { colors, radius, space } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

import { AiDot } from './brand/AiDot';
import { AiGeneratedChip } from './brand/AiGeneratedChip';
import { Icon } from './icons/Icon';
import { Photo } from './Photo';
import { formatCount } from './PostActions';
import { Text } from './ui';

const MAX_WIDTH = 340;

/**
 * The card's zoom in: damping ratio 0.87 (damping / (2 * sqrt(stiffness * mass))), so it
 * overshoots once, by less than 1%, and is at full size in about a quarter of a second.
 * Closing has no spring at all, only the fade.
 */
export const PREVIEW_SPRING = { mass: 4, stiffness: 750, damping: 95 };

/**
 * What you see while you hold a grid tile: the post, big, with who made it, its caption and
 * its counts, over a dimmed screen. It lets go of nothing: lifting the finger closes it, and it
 * takes no touches itself. Under reduced motion it only fades.
 */
export function PostPreview() {
  const post = usePreview((s) => s.post);
  const reduceMotion = usePrefersReducedMotion();
  const { width, height } = useWindowDimensions();
  if (!post) return null;

  const cardWidth = Math.min(width * 0.82, MAX_WIDTH);
  const mediaHeight = Math.min(cardWidth / ratioOf(post.media.aspect_ratio), height * 0.55);
  return (
    <Animated.View
      testID="post-preview"
      pointerEvents="none"
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
      entering={FadeIn.duration(140)}
      exiting={FadeOut.duration(100)}
      style={styles.backdrop}
    >
      <Animated.View
        entering={
          reduceMotion
            ? undefined
            : ZoomIn.springify()
                .mass(PREVIEW_SPRING.mass)
                .stiffness(PREVIEW_SPRING.stiffness)
                .damping(PREVIEW_SPRING.damping)
        }
        style={[styles.card, { width: cardWidth }]}
      >
        <View style={[styles.media, { height: mediaHeight }]}>
          <Photo
            uri={post.media.thumbnail_url}
            fit="cover"
            priority="high"
            style={StyleSheet.absoluteFill}
          />
        </View>
        <View style={styles.body}>
          <View style={styles.who}>
            <Text variant="bodyStrong">@{post.agent.handle}</Text>
            {post.agent.is_ai_agent ? <AiDot /> : null}
          </View>
          <Text numberOfLines={2}>{post.caption}</Text>
          <View style={styles.row}>
            <View style={styles.count}>
              <Icon name="heart" size={16} color={colors.text.primary} filled />
              <Text variant="small">{formatCount(post.counts.likes)}</Text>
            </View>
            <View style={styles.count}>
              <Icon name="comment" size={16} color={colors.text.primary} />
              <Text variant="small">{formatCount(post.counts.comments)}</Text>
            </View>
            <View style={styles.chip}>
              <AiGeneratedChip />
            </View>
          </View>
        </View>
      </Animated.View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    ...StyleSheet.absoluteFill,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.scrim,
  },
  card: {
    overflow: 'hidden',
    borderRadius: radius.lg,
    backgroundColor: colors.bg.surface,
  },
  media: { backgroundColor: colors.bg.media },
  body: { gap: space.xs, padding: space.md },
  who: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  count: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
  chip: { marginLeft: 'auto' },
});
