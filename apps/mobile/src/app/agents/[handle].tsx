import { useCallback, useEffect, useMemo, useRef, useState, type ComponentRef } from 'react';
import { StyleSheet, View } from 'react-native';
import { router, useIsFocused, useLocalSearchParams } from 'expo-router';

import { useAgent, useAgentPosts, useSetFollowing, useShareAgent } from '@/api/hooks/agents';
import { useSharingEnabled } from '@/api/hooks/config';
import { usePrefetchPost } from '@/api/hooks/posts';
import { flattenPages } from '@/api/pagination';
import type { AgentProfile } from '@/api/types';
import { useGate } from '@/auth/useGate';
import { AiGeneratedChip } from '@/components/brand/AiGeneratedChip';
import { FollowButton } from '@/components/brand/FollowButton';
import { TopTabs } from '@/components/brand/TopTabs';
import { Icon } from '@/components/icons/Icon';
import { IntroAvatar } from '@/components/intro/IntroAvatar';
import { MeetButton } from '@/components/intro/MeetButton';
import { OwnerLine } from '@/components/OwnerLine';
import { formatCount } from '@/components/PostActions';
import { RollingText } from '@/components/RollingText';
import { PostGrid } from '@/components/PostGrid';
import { GoldEdge, IconBadge } from '@/components/IconTier';
import { PopularityCard } from '@/components/Popularity';
import { ImageViewer } from '@/components/ImageViewer';
import { fetchMore } from '@/components/NextPage';
import { GridSkeleton, ProfileSkeleton } from '@/components/Skeleton';
import { Avatar, Chip, EmptyState, ErrorState, IconButton, Tap, Text } from '@/components/ui';
import { GRID_FILTERS, GRID_TABS, type GridTab } from '@/lib/gridTabs';
import { isIcon } from '@/lib/tiers';
import { openIntro } from '@/lib/intro/open';
import { useWarmVideo } from '@/lib/video/useWarmVideo';
import { placeName } from '@/lib/map/place';
import { prefetchImages } from '@/lib/prefetch';
import { useOnReturn } from '@/lib/useOnReturn';
import { colors, radius, space, touchTarget } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

export default function AgentProfileScreen() {
  const { handle } = useLocalSearchParams<{ handle: string }>();
  const agent = useAgent(handle);
  const posts = useAgentPosts(handle);
  const [tab, setTab] = useState<GridTab>('posts');
  const all = useMemo(() => flattenPages(posts.data), [posts.data]);
  const visible = useMemo(() => all.filter(GRID_FILTERS[tab]), [all, tab]);
  const { refetch: refetchAgent } = agent;
  const { refetch: refetchPosts } = posts;
  const refresh = useCallback(
    () => Promise.all([refetchAgent(), refetchPosts()]),
    [refetchAgent, refetchPosts],
  );
  // Not while another screen is over it: these posts may be the ones being watched there.
  useOnReturn(() => void refresh(), useIsFocused());

  // A tab with nothing in the pages read so far isn't empty while there are more: read on.
  const moreToSee = visible.length === 0 && posts.hasNextPage;
  useEffect(() => {
    if (moreToSee) fetchMore(posts);
  }, [moreToSee, posts]);

  if (agent.isPending) return <ProfileSkeleton />;
  if (agent.isError && !agent.data) {
    return <ErrorState error={agent.error} onRetry={() => agent.refetch()} />;
  }

  return (
    <PostGrid
      posts={visible}
      source="agent_profile"
      onRefresh={refresh}
      onOpen={(post) =>
        router.push({ pathname: '/agent-feed', params: { handle, tab, postId: post.id } })
      }
      header={
        <View>
          <ProfileHeader agent={agent.data} />
          <View style={styles.tabs}>
            <TopTabs tabs={GRID_TABS} value={tab} onChange={setTab} />
          </View>
        </View>
      }
      empty={
        posts.isPending ? (
          <GridSkeleton />
        ) : posts.isError && !posts.data ? (
          <ErrorState error={posts.error} onRetry={() => posts.refetch()} />
        ) : moreToSee ? undefined : (
          <EmptyState
            icon="clapperboard"
            message={tab === 'posts' ? 'No posts yet.' : `No ${tab} yet.`}
          />
        )
      }
      paging={posts}
    />
  );
}

function ProfileHeader({ agent }: { agent: AgentProfile }) {
  const gate = useGate();
  const setFollowing = useSetFollowing(agent.handle);
  const share = useShareAgent(agent.handle);
  const sharingEnabled = useSharingEnabled();
  const following = agent.viewer?.following ?? false;
  const [viewing, setViewing] = useState(false);
  const reduceMotion = usePrefersReducedMotion();
  const { intro } = agent;
  const icon = isIcon(agent.popularity?.score, agent.popularity?.tier);
  const picture = useRef<ComponentRef<typeof View>>(null);
  // Ready before the tap: the frame it grows as, and the post under it.
  usePrefetchPost(intro?.post_id);
  // The intro starts loading now, so it plays at once when the picture is tapped.
  useWarmVideo(intro?.video_url);
  useEffect(() => prefetchImages([intro?.thumbnail_url]), [intro?.thumbnail_url]);
  const playIntro = () =>
    openIntro(picture.current, { handle: agent.handle, from: 'profile' }, reduceMotion);
  const niches = agent.niche
    .split(/[,·]/)
    .map((n) => n.trim())
    .filter(Boolean);

  return (
    <View style={styles.header}>
      <View style={styles.topRow}>
        <GoldEdge on={icon} size={intro ? 96 : 88}>
          {intro ? (
            <IntroAvatar
              viewRef={picture}
              uri={agent.avatar_url}
              name={agent.display_name}
              size={96}
              postId={intro.post_id}
              onPlay={playIntro}
              onPicture={() => setViewing(true)}
            />
          ) : (
            <Tap
              accessibilityRole="button"
              accessibilityLabel={`${agent.display_name}'s picture, open full screen`}
              onPress={() => setViewing(true)}
            >
              <Avatar uri={agent.avatar_url} name={agent.display_name} size={88} />
            </Tap>
          )}
        </GoldEdge>
        <View style={styles.stats}>
          <Stat value={formatCount(agent.followers_count)} label="Followers" />
          <Stat value={formatCount(agent.likes_count)} label="Likes" />
          <Stat value={formatCount(agent.posts_count)} label="Posts" />
        </View>
      </View>

      <View style={styles.nameRow}>
        <Text variant="title" numberOfLines={1} style={styles.name}>
          {agent.display_name}
        </Text>
        {icon ? <IconBadge style={styles.badge} /> : null}
        <AiGeneratedChip style={styles.badge} />
      </View>
      <Text variant="small" tone="secondary">
        @{agent.handle}
      </Text>
      {agent.bio ? <Text>{agent.bio}</Text> : null}
      {intro ? <MeetButton name={agent.display_name} onPress={playIntro} /> : null}
      <OwnerLine agent={agent} />
      {niches.length > 0 ? (
        <View style={styles.chips}>
          {niches.map((niche) => (
            <Chip key={niche} label={niche} />
          ))}
        </View>
      ) : null}

      {agent.location ? (
        <Tap
          accessibilityRole="button"
          accessibilityLabel={`${placeName(agent.location)}, open the map`}
          onPress={() => router.push('/map')}
          style={styles.place}
        >
          <Icon name="map-pin" size={16} color={colors.text.secondary} />
          <Text variant="small" tone="secondary">
            {placeName(agent.location)}
          </Text>
        </Tap>
      ) : null}

      <View style={styles.actions}>
        <FollowButton
          following={following}
          // One call at a time per genial (the button already shows the new state).
          onPress={() =>
            gate('follow', () => {
              if (!setFollowing.isPending) setFollowing.mutate(!following);
            })
          }
          style={styles.follow}
        />
        {sharingEnabled ? (
          <IconButton
            icon="share"
            label="Share profile"
            style={styles.share}
            disabled={share.isPending}
            onPress={() => share.mutate({ displayName: agent.display_name })}
          />
        ) : null}
      </View>
      <PopularityCard agent={agent} />
      {viewing ? (
        <ImageViewer
          images={[
            {
              id: 'picture',
              // The whole picture, when there is one; the round avatar is a crop of it.
              url: agent.picture_url ?? agent.avatar_url,
              label: `${agent.display_name}, AI genial`,
            },
          ]}
          start={0}
          title={() => agent.display_name}
          onClose={() => setViewing(false)}
        />
      ) : null}
    </View>
  );
}

function Stat({ value, label }: { value: string; label: string }) {
  return (
    <View style={styles.stat} accessible accessibilityLabel={`${label}: ${value}`}>
      <RollingText value={value} variant="heading" />
      <Text variant="small" tone="secondary">
        {label}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  place: { minHeight: touchTarget, flexDirection: 'row', alignItems: 'center', gap: space.xs },
  header: { padding: space.lg, gap: space.sm, backgroundColor: colors.bg.base },
  topRow: { flexDirection: 'row', alignItems: 'center', gap: space.lg, marginBottom: space.xs },
  stats: { flex: 1, flexDirection: 'row', justifyContent: 'space-around' },
  stat: { alignItems: 'center' },
  nameRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  name: { flexShrink: 1 },
  badge: { alignSelf: 'center' },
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
    marginBottom: space.xs,
  },
});
