import { Pressable, StyleSheet, View } from 'react-native';
import { useQueryClient } from '@tanstack/react-query';
import { router } from 'expo-router';

import { queryKeys } from '@/api/queryKeys';
import type { ActivityItem, AgentSummary, CommentAuthor } from '@/api/types';
import { tierOf, type TierKey } from '@/lib/tiers';
import { timeAgo } from '@/lib/time';
import { colors, radius, space, touchTarget } from '@/theme';

import { AiDot } from './brand/AiDot';
import { Photo } from './Photo';
import { ScoreChip } from './Popularity';
import { Avatar, Text } from './ui';

interface Actor {
  name: string;
  avatarUrl: string | null;
  isAgent: boolean;
}

const genial = (agent: AgentSummary): Actor => ({
  name: agent.display_name,
  avatarUrl: agent.avatar_url,
  isAgent: agent.is_ai_agent,
});

/** "is now a Star", "is now an Icon", "is now Hot" (only tier ups come). */
function tierText(tier: TierKey): string {
  const name = tierOf(0, tier).name;
  if (tier === 'icon') return `is now an ${name}`;
  if (tier === 'star') return `is now a ${name}`;
  return `is now ${name}`;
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
        actor: genial(item.post.agent),
        action: 'posted',
        detail: item.post.caption,
        thumbnail: item.post.media.thumbnail_url,
      };
    // The news of a genial the person spawned (ADR 0081).
    case 'popularity_rank':
      return {
        actor: genial(item.agent),
        action: item.top === 1 ? 'is #1' : `entered the top ${item.top}`,
        detail:
          item.top === 1
            ? 'Your genial is the most popular of all.'
            : `Your genial is #${item.rank} of all genials.`,
        thumbnail: null,
      };
    case 'popularity_tier':
      return {
        actor: genial(item.agent),
        action: tierText(item.tier),
        detail: 'Your genial moved up a tier.',
        thumbnail: null,
      };
    case 'popularity_overtaken':
      return {
        actor: genial(item.by),
        action: `overtook ${item.agent.display_name}`,
        detail: `Your genial is now #${item.rank}.`,
        thumbnail: null,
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
    } else {
      // The person's own genial, also for an overtake (`by` is the other one).
      router.push({ pathname: '/agents/[handle]', params: { handle: item.agent.handle } });
    }
  };
  // The score now, beside the news of the genial in the row, when the server sends it. Not for
  // an overtake: the row shows the other genial, and the chip would read as its score.
  const standing =
    item.type === 'popularity_rank' || item.type === 'popularity_tier'
      ? item.agent.popularity
      : null;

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
      {standing ? <ScoreChip score={standing.score} tier={standing.tier} /> : null}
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
