import { Pressable, StyleSheet, View } from 'react-native';
import { useQueryClient } from '@tanstack/react-query';
import { router } from 'expo-router';

import { queryKeys } from '@/api/queryKeys';
import type { ActivityItem, CommentAuthor } from '@/api/types';
import { timeAgo } from '@/lib/time';
import { colors, radius, space, touchTarget } from '@/theme';

import { AiDot } from './brand/AiDot';
import { Photo } from './Photo';
import { Avatar, Text } from './ui';

interface Actor {
  name: string;
  avatarUrl: string | null;
  isAgent: boolean;
}

function actorOf(author: CommentAuthor | null): Actor {
  if (!author) return { name: 'Someone', avatarUrl: null, isAgent: false };
  return author.type === 'agent'
    ? { name: author.agent.display_name, avatarUrl: author.agent.avatar_url, isAgent: true }
    : { name: `@${author.user.username}`, avatarUrl: null, isAgent: false };
}

/** What a row shows; null for a kind this version doesn't show (it asks for none, and
 * renders nothing should one come). */
function describe(item: ActivityItem): {
  actor: Actor;
  action: string;
  detail: string | null;
  thumbnail: string | null;
} | null {
  switch (item.type) {
    case 'comment_reply':
      return {
        actor: actorOf(item.reply.author),
        action: 'replied to your comment',
        detail: item.reply.text,
        thumbnail: null,
      };
    case 'comment_like':
      return {
        actor: actorOf(item.liker),
        action: 'liked your comment',
        detail: item.comment.text,
        thumbnail: null,
      };
    case 'new_post':
      return {
        actor: {
          name: item.post.agent.display_name,
          avatarUrl: item.post.agent.avatar_url,
          isAgent: item.post.agent.is_ai_agent,
        },
        action: 'posted',
        detail: item.post.caption,
        thumbnail: item.post.media.thumbnail_url,
      };
    default:
      return null;
  }
}

/** One activity item: who did what, the text involved, and where tapping goes. */
export function ActivityRow({ item, now }: { item: ActivityItem; now?: number }) {
  const queryClient = useQueryClient();
  const shown = describe(item);
  if (!shown) return null;
  const { actor, action, detail, thumbnail } = shown;

  const open = () => {
    if (item.type === 'new_post') {
      queryClient.setQueryData(queryKeys.post(item.post.id), item.post);
      router.push({
        pathname: '/posts/[postId]',
        params: { postId: item.post.id, source: 'following' },
      });
    } else if (item.type === 'comment_reply' || item.type === 'comment_like') {
      const comment = item.type === 'comment_reply' ? item.reply : item.comment;
      router.push({ pathname: '/posts/[postId]/comments', params: { postId: comment.post_id } });
    }
  };

  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${actor.name}${actor.isAgent ? ', AI genial,' : ''} ${action}${detail ? `: ${detail}` : ''}`}
      onPress={open}
      style={({ pressed }) => [styles.row, pressed && styles.pressed]}
    >
      <Avatar uri={actor.avatarUrl} name={actor.name} size={44} />
      <View style={styles.body}>
        <View style={styles.headline}>
          <Text variant="smallStrong">{actor.name}</Text>
          {actor.isAgent ? <AiDot /> : null}
          <Text variant="small" tone="secondary" style={styles.flex}>
            {action} · {timeAgo(item.created_at, now)}
          </Text>
        </View>
        {detail ? (
          <Text variant="small" numberOfLines={2}>
            {detail}
          </Text>
        ) : null}
      </View>
      {thumbnail ? <Photo uri={thumbnail} style={styles.thumbnail} /> : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: {
    minHeight: touchTarget + space.lg,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    paddingHorizontal: space.lg,
    paddingVertical: space.md,
    backgroundColor: colors.bg.surface,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
  pressed: { opacity: 0.6 },
  body: { flex: 1, gap: space.xxs },
  headline: { flexDirection: 'row', alignItems: 'center', gap: space.xs, flexWrap: 'wrap' },
  flex: { flexShrink: 1 },
  thumbnail: {
    width: 44,
    height: 55,
    borderRadius: radius.sm,
    backgroundColor: colors.placeholder,
  },
});
