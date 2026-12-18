import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { FlashList, type ViewToken, type FlashListRef } from '@shopify/flash-list';

import { flattenPages } from '@/api/pagination';
import type { Post, PostPage, ViewSource } from '@/api/types';
import { prefetchImages, postImageUrls } from '@/lib/prefetch';
import { useOnReturn } from '@/lib/useOnReturn';
import { usePullRefresh } from '@/lib/usePullRefresh';
import { useRetapScrollToTop } from '@/lib/useRetapScrollToTop';
import { colors } from '@/theme';

import { FeedItem } from './FeedItem';
import { NextPage } from './NextPage';
import { Button, StateView } from './ui';

export const END_MESSAGE = 'You’ve seen everything. The genials are working on what’s next.';

const VIEWABILITY = { itemVisiblePercentThreshold: 80 };

/** Pictures downloaded ahead of the post on screen. */
const PREFETCH_AHEAD = 3;

/**
 * Posts whose video is made ready (paused, first frame drawn): the one before the post on
 * screen, the post itself and the next two, so a swipe in either direction lands on a
 * video that is already there.
 */
export function shouldPreload(index: number, activeIndex: number): boolean {
  const ahead = index - activeIndex;
  return ahead >= -1 && ahead <= 2;
}

interface FeedPagerProps {
  pages: { pages: PostPage[] } | undefined;
  source: ViewSource;
  /** The screen is focused and this feed is the visible one. */
  focused: boolean;
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  fetchNextPage: () => void;
  /** The next page didn't load: the bottom offers Retry. */
  nextPageFailed?: boolean;
  /** Reads the feed again; resolves once it has. */
  onRefresh: () => unknown;
  /**
   * With it, coming back to the app on the first post reads the feed again (Home). It gives
   * that read up, for a reader who starts to move before it answers.
   */
  stopReturnRefresh?: () => void;
  /** The post to open on; the first one without it, or if it isn't there. */
  startAt?: string;
  /** The reader went past the first post. */
  onMoved?: () => void;
  /** Room to keep clear at the bottom of each post (a tab bar floating over the feed). */
  bottomInset?: number;
}

/** Vertical full-screen paging; only the visible post plays, its neighbours preload. */
export function FeedPager({
  pages,
  source,
  focused,
  hasNextPage,
  isFetchingNextPage,
  fetchNextPage,
  nextPageFailed = false,
  onRefresh,
  stopReturnRefresh,
  startAt,
  onMoved,
  bottomInset,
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
  // For You has an end screen after its last post; no post plays while it shows.
  const ends = source === 'for_you' && !hasNextPage;
  // After the last post: that screen, or the wait for the next page. No post plays on it.
  const waiting = isFetchingNextPage || nextPageFailed;
  const hasTail = ends || waiting;
  // How many posts there were when the reader went past the last one.
  const [pastLast, setPastLast] = useState<number | null>(null);
  const atEnd = pastLast === posts.length;
  // The page waited for came in under the reader: its first post is the one on screen.
  if (pastLast !== null && pastLast < posts.length) {
    setPastLast(null);
    setActiveIndex(pastLast);
  }
  const list = useRef<FlashListRef<Post>>(null);
  useRetapScrollToTop(list);

  // A refresh from the first post shows the new first post. The list would rather keep the old
  // one in view, with the new ones out of sight above it: so it is made again, at the top.
  const [topWas, setTopWas] = useState<string | null>(null);
  const [generation, setGeneration] = useState(0);
  if (topWas !== null && posts[0] && posts[0].id !== topWas) {
    setTopWas(null);
    setGeneration((n) => n + 1);
    setActiveIndex(startIndex);
  }
  const onFirst = activeIndex === 0 && !atEnd;
  const refresh = () => {
    if (onFirst) setTopWas(posts[0]?.id ?? null);
    return onRefresh();
  };
  const pull = usePullRefresh(refresh);
  const returning = useRef(false);
  useOnReturn(() => {
    if (!stopReturnRefresh || !onFirst) return;
    returning.current = true;
    void Promise.resolve(refresh()).finally(() => (returning.current = false));
  });
  // A finger on the feed: what is under it stays.
  const onScrollBeginDrag = () => {
    setTopWas(null);
    if (returning.current) {
      returning.current = false;
      stopReturnRefresh?.();
    }
  };

  // Must stay the same function for the list's lifetime (FlashList doesn't support swapping it).
  const moved = useRef(onMoved);
  useEffect(() => {
    moved.current = onMoved;
  });
  const onViewableItemsChanged = useCallback(
    ({ viewableItems }: { viewableItems: ViewToken<Post>[] }) => {
      const visible = viewableItems.find((token) => token.isViewable && token.index !== null);
      if (visible?.index == null) return;
      setActiveIndex(visible.index);
      if (visible.index > 0) moved.current?.();
    },
    [],
  );

  // Pictures of the next few posts, so they are in the cache when the user gets there.
  useEffect(() => {
    prefetchImages(
      posts.slice(activeIndex, activeIndex + 1 + PREFETCH_AHEAD).flatMap(postImageUrls),
    );
  }, [posts, activeIndex]);

  const onEndReached = useCallback(() => {
    if (hasNextPage && !isFetchingNextPage && !nextPageFailed) fetchNextPage();
  }, [hasNextPage, isFetchingNextPage, nextPageFailed, fetchNextPage]);

  return (
    <View
      testID="feed-pager"
      style={styles.container}
      onLayout={(e) => setHeight(e.nativeEvent.layout.height)}
    >
      {height > 0 ? (
        <FlashList
          key={generation}
          ref={list}
          data={posts}
          initialScrollIndex={startIndex}
          keyExtractor={(post) => post.id}
          extraData={{ activeIndex, focused, height, atEnd }}
          renderItem={({ item, index }) => (
            <FeedItem
              post={item}
              height={height}
              active={focused && !atEnd && index === activeIndex}
              preload={shouldPreload(index, activeIndex)}
              source={source}
              bottomInset={bottomInset}
            />
          )}
          pagingEnabled
          decelerationRate="fast"
          showsVerticalScrollIndicator={false}
          viewabilityConfig={VIEWABILITY}
          onViewableItemsChanged={onViewableItemsChanged}
          onEndReached={onEndReached}
          onEndReachedThreshold={2}
          ListFooterComponent={
            ends ? (
              <View testID="feed-end" style={{ height }}>
                <StateView icon="genial" message={END_MESSAGE} onMedia>
                  <Button
                    title="Back to top"
                    variant="secondary"
                    onPress={() => list.current?.scrollToOffset({ offset: 0, animated: true })}
                  />
                </StateView>
              </View>
            ) : waiting ? (
              <View testID="feed-next" style={[styles.next, { height }]}>
                <NextPage loading={isFetchingNextPage} onRetry={fetchNextPage} onMedia />
              </View>
            ) : null
          }
          onScroll={(event) => {
            const past = event.nativeEvent.contentOffset.y > (posts.length - 0.5) * height;
            setPastLast(hasTail && past ? posts.length : null);
          }}
          scrollEventThrottle={32}
          onScrollBeginDrag={onScrollBeginDrag}
          refreshing={pull.refreshing}
          onRefresh={pull.onRefresh}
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
  next: { justifyContent: 'center' },
});
