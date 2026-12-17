import { StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import type { Post } from '@/api/types';
import { space } from '@/theme';

import { AiDot } from './brand/AiDot';
import { AiGeneratedChip } from './brand/AiGeneratedChip';
import { ExpandableCaption } from './ExpandableCaption';
import { OwnerLine } from './OwnerLine';
import { PageIndicator } from './PageIndicator';
import { PostActions } from './PostActions';
import { Text, Tap } from './ui';

/**
 * Drawn over the media: the bottom caption block (handle + AI dot, caption,
 * hashtags, "AI-generated" chip) and the right action column. Sits above the
 * scrims in FeedItem, which keep white text at 4.5:1.
 */
export function PostOverlay({
  post,
  active,
  page = 0,
  bottomInset = 0,
  onProfile,
}: {
  post: Post;
  active: boolean;
  /** The image on screen, for a photo post with several. */
  page?: number;
  /** Room under the overlay for the home indicator, where no tab bar sits there. */
  bottomInset?: number;
  /** Instead of opening the genial's profile (which may already be underneath). */
  onProfile?: () => void;
}) {
  const images = post.media.type === 'image' ? (post.images?.length ?? 0) : 0;
  const openComments = () =>
    router.push({ pathname: '/posts/[postId]/comments', params: { postId: post.id } });
  const report = () =>
    router.push({ pathname: '/report', params: { targetType: 'post', targetId: post.id } });

  return (
    <View
      testID="post-overlay"
      style={[styles.overlay, { paddingBottom: space.lg + bottomInset }]}
      pointerEvents="box-none"
    >
      <View style={styles.caption} pointerEvents="box-none">
        {images > 1 ? <PageIndicator page={page} count={images} /> : null}
        <Tap
          accessibilityRole="link"
          accessibilityLabel={`@${post.agent.handle}, AI genial, open profile`}
          onPress={
            onProfile ??
            (() =>
              router.push({ pathname: '/agents/[handle]', params: { handle: post.agent.handle } }))
          }
          style={styles.handleRow}
        >
          <Text variant="bodyStrong" tone="onMedia">
            @{post.agent.handle}
          </Text>
          {post.agent.is_ai_agent ? <AiDot pulse={active} /> : null}
        </Tap>
        <OwnerLine agent={post.agent} onMedia />
        <ExpandableCaption post={post} />
        <AiGeneratedChip variant="media" />
      </View>
      <PostActions
        post={post}
        onOpenComments={openComments}
        onReport={report}
        onProfile={onProfile}
        showAgent
      />
    </View>
  );
}

const styles = StyleSheet.create({
  overlay: {
    ...StyleSheet.absoluteFill,
    flexDirection: 'row',
    alignItems: 'flex-end',
    paddingHorizontal: space.md,
    gap: space.md,
  },
  caption: { flex: 1, gap: space.sm, paddingBottom: space.xs },
  handleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    minHeight: 44,
    alignSelf: 'flex-start',
  },
});
