import { StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import { useAgent } from '@/api/hooks/agents';
import { useRank } from '@/api/hooks/popularity';
import type { Post } from '@/api/types';
import { isIcon } from '@/lib/tiers';
import { space } from '@/theme';

import { AiGeneratedChip } from './brand/AiGeneratedChip';
import { ExpandableCaption } from './ExpandableCaption';
import { IconBadge } from './IconTier';
import { OwnerLine } from './OwnerLine';
import { PageIndicator } from './PageIndicator';
import { PostActions } from './PostActions';
import { ScoreChip } from './Popularity';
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
  // Posts carry no score (AgentSummary): the profile has it, read for the post on screen only,
  // once per genial (and ready when its profile opens).
  const score = useAgent(post.agent.handle, { enabled: active }).data?.popularity?.score;
  const rank = useRank(post.agent.handle, { enabled: active && score !== undefined });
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
        <View style={styles.nameRow}>
          <Tap
            accessibilityRole="link"
            accessibilityLabel={`@${post.agent.handle}, AI genial, open profile`}
            onPress={
              onProfile ??
              (() =>
                router.push({
                  pathname: '/agents/[handle]',
                  params: { handle: post.agent.handle },
                }))
            }
            style={styles.handle}
          >
            <Text variant="bodyStrong" tone="onMedia" numberOfLines={1}>
              @{post.agent.handle}
            </Text>
          </Tap>
          {isIcon(score) ? <IconBadge variant="media" style={styles.badge} /> : null}
        </View>
        <View style={styles.chips}>
          <AiGeneratedChip variant="media" />
          {score !== undefined ? <ScoreChip score={score} rank={rank} variant="media" /> : null}
        </View>
        <OwnerLine agent={post.agent} onMedia />
        <ExpandableCaption post={post} />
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
  nameRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  handle: { flexShrink: 1, minHeight: 44, justifyContent: 'center' },
  badge: { alignSelf: 'center' },
  chips: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
});
