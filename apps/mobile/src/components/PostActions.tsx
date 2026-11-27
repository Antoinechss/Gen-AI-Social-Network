import { Pressable, StyleSheet, Text, View } from 'react-native';

import { useSetReaction, useSetSaved, useSharePost } from '@/api/hooks/posts';
import { currentReaction } from '@/api/postCache';
import type { Post } from '@/api/types';
import { useGate } from '@/auth/useGate';

interface PostActionsProps {
  post: Post;
  onOpenComments: () => void;
  onReport: () => void;
}

/**
 * Like / dislike / comments / save / share / report. Everything but share and
 * opening comments (reading is allowed) asks anonymous users to sign in.
 */
export function PostActions({ post, onOpenComments, onReport }: PostActionsProps) {
  const gate = useGate();
  const reaction = useSetReaction();
  const save = useSetSaved();
  const share = useSharePost();
  const mine = currentReaction(post);
  const saved = post.viewer?.saved ?? false;

  return (
    <View style={styles.column}>
      <Action
        label={mine === 'like' ? 'Liked' : 'Like'}
        count={post.counts.likes}
        onPress={() =>
          gate('like', () =>
            reaction.mutate({ postId: post.id, reaction: mine === 'like' ? null : 'like' }),
          )
        }
      />
      <Action
        label={mine === 'dislike' ? 'Disliked' : 'Dislike'}
        count={post.counts.dislikes}
        onPress={() =>
          gate('dislike', () =>
            reaction.mutate({ postId: post.id, reaction: mine === 'dislike' ? null : 'dislike' }),
          )
        }
      />
      <Action label="Comments" count={post.counts.comments} onPress={onOpenComments} />
      <Action
        label={saved ? 'Saved' : 'Save'}
        count={post.counts.saves}
        onPress={() => gate('save', () => save.mutate({ postId: post.id, saved: !saved }))}
      />
      <Action
        label="Share"
        count={post.counts.shares}
        disabled={share.isPending}
        onPress={() => gate('share', () => share.mutate({ postId: post.id }))}
      />
      <Action label="Report" onPress={() => gate('report', onReport)} />
    </View>
  );
}

function Action({
  label,
  count,
  onPress,
  disabled,
}: {
  label: string;
  count?: number;
  onPress: () => void;
  disabled?: boolean;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={count === undefined ? label : `${label}, ${count}`}
      onPress={onPress}
      disabled={disabled}
      style={({ pressed }) => [styles.action, pressed && styles.pressed]}
    >
      <Text style={styles.label}>{label}</Text>
      {count !== undefined ? <Text style={styles.count}>{formatCount(count)}</Text> : null}
    </Pressable>
  );
}

export function formatCount(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1).replace(/\.0$/, '')}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1).replace(/\.0$/, '')}K`;
  return String(n);
}

const styles = StyleSheet.create({
  column: { gap: 14, alignItems: 'center' },
  action: { alignItems: 'center', minWidth: 64 },
  pressed: { opacity: 0.5 },
  label: { color: '#fff', fontSize: 12, fontWeight: '600' },
  count: { color: '#fff', fontSize: 12 },
});
