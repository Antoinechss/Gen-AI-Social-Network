import { useMemo } from 'react';
import { StyleSheet, View } from 'react-native';
import { useIsFocused, useLocalSearchParams } from 'expo-router';

import { useAgentPosts } from '@/api/hooks/agents';
import { FeedPager } from '@/components/FeedPager';
import { MediaStatusBar } from '@/components/MediaStatusBar';
import { FeedSkeleton } from '@/components/Skeleton';
import { ErrorState } from '@/components/ui';
import { GRID_FILTERS, gridTab } from '@/lib/gridTabs';
import { colors } from '@/theme';

/** An agent's posts full screen, newest first, opened at the post tapped in its grid. */
export default function AgentFeedScreen() {
  const params = useLocalSearchParams<{ handle: string; postId: string; tab?: string }>();
  const feed = useAgentPosts(params.handle);
  const focused = useIsFocused();
  const tab = gridTab(params.tab);
  const pages = useMemo(
    () =>
      feed.data && {
        pages: feed.data.pages.map((page) => ({
          ...page,
          items: page.items.filter(GRID_FILTERS[tab]),
        })),
      },
    [feed.data, tab],
  );

  if (feed.isPending) {
    return (
      <>
        <MediaStatusBar />
        <FeedSkeleton />
      </>
    );
  }
  if (feed.isError && !feed.data) {
    return (
      <>
        <MediaStatusBar />
        <ErrorState error={feed.error} onRetry={() => feed.refetch()} onMedia />
      </>
    );
  }

  return (
    <View style={styles.container}>
      <MediaStatusBar />
      <FeedPager
        pages={pages}
        startAt={params.postId}
        source="agent_profile"
        focused={focused}
        hasNextPage={feed.hasNextPage}
        isFetchingNextPage={feed.isFetchingNextPage}
        fetchNextPage={() => void feed.fetchNextPage()}
        nextPageFailed={feed.isFetchNextPageError}
        onRefresh={() => feed.refetch()}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg.media },
});
