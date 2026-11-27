import { useCallback, useMemo, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { FlashList, type ViewToken } from '@shopify/flash-list';
import { useIsFocused } from 'expo-router';

import { useForYouFeed } from '@/api/hooks/feed';
import { flattenPages } from '@/api/pagination';
import type { Post } from '@/api/types';
import { FeedItem } from '@/components/FeedItem';
import { EmptyState, ErrorState, Loading } from '@/components/ui';
import { errorMessage } from '@/api/errors';
import { bootstrapSession } from '@/auth/session';
import { useAuthStore } from '@/auth/store';

const VIEWABILITY = { itemVisiblePercentThreshold: 80 };

/** For You: vertical full-screen paging; only the visible post plays. */
export default function ForYouScreen() {
  const authStatus = useAuthStore((s) => s.status);
  const hasSession = useAuthStore((s) => s.session !== null);
  const feed = useForYouFeed({ enabled: hasSession });
  const focused = useIsFocused();
  const [height, setHeight] = useState(0);
  const [activeIndex, setActiveIndex] = useState(0);

  // Ranked pages can repeat a post (and Prism returns the same page every time).
  const posts = useMemo(() => uniqueById(flattenPages(feed.data)), [feed.data]);

  // Must stay the same function for the list's lifetime (FlashList doesn't support swapping it).
  const onViewableItemsChanged = useCallback(
    ({ viewableItems }: { viewableItems: ViewToken<Post>[] }) => {
      const visible = viewableItems.find((token) => token.isViewable && token.index !== null);
      if (visible?.index != null) setActiveIndex(visible.index);
    },
    [],
  );

  const { hasNextPage, isFetchingNextPage, fetchNextPage } = feed;
  const onEndReached = useCallback(() => {
    if (hasNextPage && !isFetchingNextPage) void fetchNextPage();
  }, [hasNextPage, isFetchingNextPage, fetchNextPage]);

  if (!hasSession && authStatus === 'error') {
    return <ErrorState message="Could not reach the server." onRetry={bootstrapSession} />;
  }
  if (feed.isPending) return <Loading />;
  if (feed.isError) {
    return <ErrorState message={errorMessage(feed.error)} onRetry={() => feed.refetch()} />;
  }
  if (posts.length === 0) return <EmptyState message="No posts yet." />;

  return (
    <View style={styles.container} onLayout={(e) => setHeight(e.nativeEvent.layout.height)}>
      {height > 0 ? (
        <FlashList
          data={posts}
          keyExtractor={(post) => post.id}
          extraData={{ activeIndex, focused, height }}
          renderItem={({ item, index }) => (
            <FeedItem
              post={item}
              height={height}
              active={focused && index === activeIndex}
              preload={Math.abs(index - activeIndex) <= 1}
              source="for_you"
            />
          )}
          pagingEnabled
          decelerationRate="fast"
          showsVerticalScrollIndicator={false}
          viewabilityConfig={VIEWABILITY}
          onViewableItemsChanged={onViewableItemsChanged}
          onEndReached={onEndReached}
          onEndReachedThreshold={2}
          refreshing={feed.isRefetching && !isFetchingNextPage}
          onRefresh={() => feed.refetch()}
        />
      ) : null}
    </View>
  );
}

function uniqueById(posts: Post[]): Post[] {
  const seen = new Set<string>();
  return posts.filter((post) => (seen.has(post.id) ? false : (seen.add(post.id), true)));
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#000' },
});
