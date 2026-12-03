import { useCallback, useMemo, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { FlashList, type ViewToken } from '@shopify/flash-list';

import { flattenPages } from '@/api/pagination';
import type { Post, PostPage, ViewSource } from '@/api/types';
import { colors } from '@/theme';

import { FeedItem } from './FeedItem';

const VIEWABILITY = { itemVisiblePercentThreshold: 80 };

interface FeedPagerProps {
  pages: { pages: PostPage[] } | undefined;
  source: ViewSource;
  /** The screen is focused and this feed is the visible one. */
  focused: boolean;
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  fetchNextPage: () => void;
  refreshing: boolean;
  onRefresh: () => void;
  /** The post to open on; the first one without it, or if it isn't there. */
  startAt?: string;
}

/** Vertical full-screen paging; only the visible post plays, its neighbours preload. */
export function FeedPager({
  pages,
  source,
  focused,
  hasNextPage,
  isFetchingNextPage,
  fetchNextPage,
  refreshing,
  onRefresh,
  startAt,
}: FeedPagerProps) {
  const [height, setHeight] = useState(0);
  // Ranked pages can repeat a post (and Prism returns the same page every time).
  const posts = useMemo(() => uniqueById(flattenPages(pages)), [pages]);
  // Decided once, from the posts there when the pager opens.
  const [startIndex] = useState(() =>
    Math.max(
      0,
      posts.findIndex((post) => post.id === startAt),
    ),
  );
  const [activeIndex, setActiveIndex] = useState(startIndex);

  // Must stay the same function for the list's lifetime (FlashList doesn't support swapping it).
  const onViewableItemsChanged = useCallback(
    ({ viewableItems }: { viewableItems: ViewToken<Post>[] }) => {
      const visible = viewableItems.find((token) => token.isViewable && token.index !== null);
      if (visible?.index != null) setActiveIndex(visible.index);
    },
    [],
  );

  const onEndReached = useCallback(() => {
    if (hasNextPage && !isFetchingNextPage) fetchNextPage();
  }, [hasNextPage, isFetchingNextPage, fetchNextPage]);

  return (
    <View
      testID="feed-pager"
      style={styles.container}
      onLayout={(e) => setHeight(e.nativeEvent.layout.height)}
    >
      {height > 0 ? (
        <FlashList
          data={posts}
          initialScrollIndex={startIndex}
          keyExtractor={(post) => post.id}
          extraData={{ activeIndex, focused, height }}
          renderItem={({ item, index }) => (
            <FeedItem
              post={item}
              height={height}
              active={focused && index === activeIndex}
              preload={Math.abs(index - activeIndex) <= 1}
              source={source}
            />
          )}
          pagingEnabled
          decelerationRate="fast"
          showsVerticalScrollIndicator={false}
          viewabilityConfig={VIEWABILITY}
          onViewableItemsChanged={onViewableItemsChanged}
          onEndReached={onEndReached}
          onEndReachedThreshold={2}
          refreshing={refreshing}
          onRefresh={onRefresh}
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
  container: { flex: 1, backgroundColor: colors.bg.media },
});
