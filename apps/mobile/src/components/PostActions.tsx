import { Pressable, StyleSheet, View } from 'react-native';

import { useSharingEnabled } from '@/api/hooks/config';
import { useSetReaction, useSetSaved, useSharePost } from '@/api/hooks/posts';
import { currentReaction } from '@/api/postCache';
import type { Post } from '@/api/types';
import { useGate } from '@/auth/useGate';
import { colors, space, touchTarget } from '@/theme';
import { mediaShadow } from '@/theme/shadows';

import { FeedAgentAvatar } from './FeedAgentAvatar';
import { Icon, type IconName } from './icons/Icon';
import { Text } from './ui';

interface PostActionsProps {
  post: Post;
  onOpenComments: () => void;
  onReport: () => void;
  /** Show the agent avatar with its "+" at the top (feed). */
  showAgent?: boolean;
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
      {showAgent ? <FeedAgentAvatar post={post} /> : null}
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
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={count === undefined ? label : `${label}, ${count}`}
      accessibilityState={{ selected: active, disabled: !!disabled }}
      onPress={onPress}
      disabled={disabled}
      style={({ pressed }) => [styles.action, pressed && styles.pressed]}
    >
      <View testID="action-icon" style={mediaShadow.icon}>
        <Icon name={icon} size={30} color={colors.text.onMedia} filled={active} />
      </View>
      {count !== undefined ? (
        <Text variant="count" tone="onMedia" style={mediaShadow.text}>
          {formatCount(count)}
        </Text>
      ) : null}
    </Pressable>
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
  pressed: { opacity: 0.5 },
});
