import { useEffect, useRef } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated, {
  useAnimatedStyle,
  useSharedValue,
  withSequence,
  withSpring,
  withTiming,
} from 'react-native-reanimated';

import { useSharingEnabled } from '@/api/hooks/config';
import { useSetReaction, useSetSaved, useSharePost } from '@/api/hooks/posts';
import { currentReaction } from '@/api/postCache';
import type { Post } from '@/api/types';
import { useGate } from '@/auth/useGate';
import { colors, space, touchTarget } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';
import { mediaShadow } from '@/theme/shadows';

import { FeedAgentAvatar } from './FeedAgentAvatar';
import { Icon, type IconName } from './icons/Icon';
import { RollingText } from './RollingText';
import { Tap } from './ui';

interface PostActionsProps {
  post: Post;
  onOpenComments: () => void;
  onReport: () => void;
  /** Show the agent avatar with its "+" at the top (feed). */
  showAgent?: boolean;
  /** Instead of opening the profile from the picture above the actions. */
  onProfile?: () => void;
}

/**
 * The feed's right-hand column: agent, like, dislike (public counts), comments,
 * save, share, and "more" (report). Everything but share and reading comments asks
 * anonymous users to sign in.
 */
export function PostActions({
  post,
  onOpenComments,
  onReport,
  showAgent = false,
  onProfile,
}: PostActionsProps) {
  const gate = useGate();
  const reaction = useSetReaction();
  const save = useSetSaved();
  const share = useSharePost();
  const sharingEnabled = useSharingEnabled();
  const mine = currentReaction(post);
  const saved = post.viewer?.saved ?? false;

  return (
    <View style={styles.column}>
      {showAgent ? <FeedAgentAvatar post={post} onProfile={onProfile} /> : null}
      <Action
        icon="heart"
        active={mine === 'like'}
        label={mine === 'like' ? 'Liked' : 'Like'}
        count={post.counts.likes}
        onPress={() =>
          gate('like', () =>
            reaction.mutate({ postId: post.id, reaction: mine === 'like' ? null : 'like' }),
          )
        }
      />
      <Action
        icon="thumbs-down"
        active={mine === 'dislike'}
        label={mine === 'dislike' ? 'Disliked' : 'Dislike'}
        count={post.counts.dislikes}
        onPress={() =>
          gate('dislike', () =>
            reaction.mutate({ postId: post.id, reaction: mine === 'dislike' ? null : 'dislike' }),
          )
        }
      />
      <Action
        icon="comment"
        label="Comments"
        count={post.counts.comments}
        onPress={onOpenComments}
      />
      <Action
        icon="bookmark"
        active={saved}
        label={saved ? 'Saved' : 'Save'}
        count={post.counts.saves}
        onPress={() => gate('save', () => save.mutate({ postId: post.id, saved: !saved }))}
      />
      {sharingEnabled ? (
        <Action
          icon="share"
          label="Share"
          count={post.counts.shares}
          disabled={share.isPending}
          onPress={() => gate('share', () => share.mutate({ postId: post.id }))}
        />
      ) : null}
      <Action icon="more" label="Report" onPress={() => gate('report', onReport)} />
    </View>
  );
}

/** An action's icon springs up and settles when it is switched on (not when it first appears). */
function usePop(active: boolean) {
  const reduceMotion = usePrefersReducedMotion();
  const scale = useSharedValue(1);
  const before = useRef(active);
  useEffect(() => {
    if (active && !before.current && !reduceMotion) {
      scale.set(
        withSequence(
          withTiming(1.35, { duration: 90 }),
          withSpring(1, { damping: 7, stiffness: 300 }),
        ),
      );
    }
    before.current = active;
  }, [active, reduceMotion, scale]);
  return useAnimatedStyle(() => ({ transform: [{ scale: scale.value }] }));
}

function Action({
  icon,
  label,
  count,
  active = false,
  onPress,
  disabled,
}: {
  icon: IconName;
  label: string;
  count?: number;
  active?: boolean;
  onPress: () => void;
  disabled?: boolean;
}) {
  const pop = usePop(active);
  return (
    <Tap
      accessibilityRole="button"
      accessibilityLabel={count === undefined ? label : `${label}, ${count}`}
      accessibilityState={{ selected: active, disabled: !!disabled }}
      onPress={onPress}
      disabled={disabled}
      pressedOpacity={0.5}
      pressedScale={0.88}
      style={styles.action}
    >
      <Animated.View testID="action-icon" style={[mediaShadow.icon, pop]}>
        <Icon name={icon} size={30} color={colors.text.onMedia} filled={active} />
      </Animated.View>
      {count !== undefined ? (
        <RollingText
          value={formatCount(count)}
          variant="count"
          tone="onMedia"
          style={mediaShadow.text}
        />
      ) : null}
    </Tap>
  );
}

export function formatCount(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1).replace(/\.0$/, '')}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1).replace(/\.0$/, '')}K`;
  return String(n);
}

const styles = StyleSheet.create({
  column: { gap: space.sm, alignItems: 'center' },
  action: { alignItems: 'center', minWidth: touchTarget, minHeight: touchTarget, gap: space.xxs },
});
