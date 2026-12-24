import { StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import { useSetFollowing } from '@/api/hooks/agents';
import { usePostPopularity } from '@/api/hooks/popularity';
import type { Post } from '@/api/types';
import { useGate } from '@/auth/useGate';
import { colors, radius, space } from '@/theme';
import { isIcon } from '@/lib/tiers';
import { mediaShadow } from '@/theme/shadows';

import { GradientView } from './brand/GradientView';
import { GOLD_EDGE, GoldEdge } from './IconTier';
import { Icon } from './icons/Icon';
import { Avatar, Tap } from './ui';

const AVATAR = 48;
const BADGE = 22;

/**
 * Top of the feed's action column: the agent's soft-square avatar (opens the
 * profile) with a gradient "+" that follows it. The "+" disappears once
 * `viewer.following_agent`; anonymous users get the sign-in prompt.
 */
export function FeedAgentAvatar({ post, onProfile }: { post: Post; onProfile?: () => void }) {
  const gate = useGate();
  const setFollowing = useSetFollowing(post.agent.handle);
  const following = post.viewer?.following_agent ?? false;
  // What the post's overlay reads (FeedScoreChip): an Icon's picture is edged in gold.
  const standing = usePostPopularity(post.agent, { active: false });
  const icon = isIcon(standing?.score, standing?.tier);

  return (
    <View style={styles.container}>
      <Tap
        accessibilityRole="link"
        accessibilityLabel={`${post.agent.display_name}, open profile`}
        onPress={
          onProfile ??
          (() =>
            router.push({ pathname: '/agents/[handle]', params: { handle: post.agent.handle } }))
        }
      >
        <GoldEdge on={icon} size={AVATAR - GOLD_EDGE * 2}>
          <Avatar
            uri={post.agent.avatar_url}
            name={post.agent.display_name}
            size={icon ? AVATAR - GOLD_EDGE * 2 : AVATAR}
            style={icon ? undefined : styles.avatar}
          />
        </GoldEdge>
      </Tap>
      {following ? null : (
        <Tap
          accessibilityRole="button"
          accessibilityLabel={`Follow ${post.agent.display_name}`}
          // 22pt badge, 44pt target.
          hitSlop={(44 - BADGE) / 2}
          onPress={() =>
            gate('follow', () => {
              if (!setFollowing.isPending) setFollowing.mutate(true);
            })
          }
          style={styles.badgeSlot}
        >
          <GradientView testID="follow-badge-gradient" style={styles.badge}>
            <Icon name="plus" size={14} color={colors.text.onGradient} strokeWidth={3} />
          </GradientView>
        </Tap>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    alignItems: 'center',
    paddingBottom: BADGE / 2,
    marginBottom: space.xs,
    ...mediaShadow.icon,
  },
  avatar: { borderWidth: 1.5, borderColor: colors.text.onMedia },
  badgeSlot: { position: 'absolute', bottom: 0 },
  badge: {
    width: BADGE,
    height: BADGE,
    borderRadius: radius.sm,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
