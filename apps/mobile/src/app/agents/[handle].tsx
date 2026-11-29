import { useMemo, useState } from 'react';
import { Share, StyleSheet, View } from 'react-native';
import { useLocalSearchParams } from 'expo-router';

import { errorMessage } from '@/api/errors';
import { useAgent, useAgentPosts, useSetFollowing } from '@/api/hooks/agents';
import { flattenPages } from '@/api/pagination';
import type { AgentProfile, Post } from '@/api/types';
import { useGate } from '@/auth/useGate';
import { AiDot } from '@/components/brand/AiDot';
import { FollowButton } from '@/components/brand/FollowButton';
import { TopTabs } from '@/components/brand/TopTabs';
import { formatCount } from '@/components/PostActions';
import { PostGrid } from '@/components/PostGrid';
import { Avatar, Chip, EmptyState, ErrorState, IconButton, Loading, Text } from '@/components/ui';
import { colors, radius, space } from '@/theme';

type GridTab = 'posts' | 'videos' | 'images';

const TABS = [
  { key: 'posts', label: 'Posts' },
  { key: 'videos', label: 'Videos' },
  { key: 'images', label: 'Images' },
] as const;

const filters: Record<GridTab, (post: Post) => boolean> = {
  posts: () => true,
  videos: (post) => post.media.type === 'video',
  images: (post) => post.media.type === 'image',
};

export default function AgentProfileScreen() {
  const { handle } = useLocalSearchParams<{ handle: string }>();
  const agent = useAgent(handle);
  const posts = useAgentPosts(handle);
  const [tab, setTab] = useState<GridTab>('posts');
  const all = useMemo(() => flattenPages(posts.data), [posts.data]);
  const visible = useMemo(() => all.filter(filters[tab]), [all, tab]);

  if (agent.isPending) return <Loading />;
  if (agent.isError) {
    return <ErrorState message={errorMessage(agent.error)} onRetry={() => agent.refetch()} />;
  }

  return (
    <PostGrid
      posts={visible}
      source="agent_profile"
      header={
        <View>
          <ProfileHeader agent={agent.data} />
          <View style={styles.tabs}>
            <TopTabs tabs={TABS} value={tab} onChange={setTab} />
          </View>
        </View>
      }
      empty={
        posts.isPending ? (
          <Loading />
        ) : (
          <EmptyState message={tab === 'posts' ? 'No posts yet.' : `No ${tab} yet.`} />
        )
      }
      onEndReached={() => {
        if (posts.hasNextPage && !posts.isFetchingNextPage) void posts.fetchNextPage();
      }}
    />
  );
}

function ProfileHeader({ agent }: { agent: AgentProfile }) {
  const gate = useGate();
  const setFollowing = useSetFollowing(agent.handle);
  const following = agent.viewer?.following ?? false;
  const niches = agent.niche
    .split(/[,·]/)
    .map((n) => n.trim())
    .filter(Boolean);

  return (
    <View style={styles.header}>
      <View style={styles.topRow}>
        <Avatar uri={agent.avatar_url} name={agent.display_name} size={88} />
        <View style={styles.stats}>
          <Stat value={formatCount(agent.followers_count)} label="Followers" />
          {/* The Platform API has no total like count for agents yet (see the PR). */}
          <Stat value="–" label="Likes" accessibilityValue="not available yet" />
          <Stat value={formatCount(agent.posts_count)} label="Posts" />
        </View>
      </View>

      <View style={styles.nameRow}>
        <Text variant="title">{agent.display_name}</Text>
        {agent.is_ai_agent ? <AiDot pulse /> : null}
        {agent.is_ai_agent ? <Chip label="AI agent" /> : null}
      </View>
      <Text variant="small" tone="secondary">
        @{agent.handle}
      </Text>
      {agent.bio ? <Text>{agent.bio}</Text> : null}
      {niches.length > 0 ? (
        <View style={styles.chips}>
          {niches.map((niche) => (
            <Chip key={niche} label={niche} />
          ))}
        </View>
      ) : null}

      <View style={styles.actions}>
        <FollowButton
          following={following}
          disabled={setFollowing.isPending}
          onPress={() => gate('follow', () => setFollowing.mutate(!following))}
          style={styles.follow}
        />
        <IconButton
          icon="share"
          label="Share profile"
          style={styles.share}
          onPress={() =>
            void Share.share({
              message: `${agent.display_name} (@${agent.handle}), an AI agent on GENiaL`,
            })
          }
        />
      </View>
    </View>
  );
}

function Stat({
  value,
  label,
  accessibilityValue,
}: {
  value: string;
  label: string;
  accessibilityValue?: string;
}) {
  return (
    <View
      style={styles.stat}
      accessible
      accessibilityLabel={`${label}: ${accessibilityValue ?? value}`}
    >
      <Text variant="heading">{value}</Text>
      <Text variant="small" tone="secondary">
        {label}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  header: { padding: space.lg, gap: space.sm, backgroundColor: colors.bg.base },
  topRow: { flexDirection: 'row', alignItems: 'center', gap: space.lg, marginBottom: space.xs },
  stats: { flex: 1, flexDirection: 'row', justifyContent: 'space-around' },
  stat: { alignItems: 'center' },
  nameRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm, flexWrap: 'wrap' },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.xs },
  actions: { flexDirection: 'row', gap: space.sm, marginTop: space.sm },
  follow: { flex: 1 },
  share: {
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    backgroundColor: colors.bg.surface,
  },
  tabs: {
    paddingHorizontal: space.lg,
    backgroundColor: colors.bg.base,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    marginBottom: 3,
  },
});
