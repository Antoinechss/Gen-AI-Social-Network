import { useRef, type ReactElement } from 'react';
import { Dimensions, StyleSheet, View } from 'react-native';
import { FlashList, type FlashListRef } from '@shopify/flash-list';
import { useQueryClient } from '@tanstack/react-query';
import { router } from 'expo-router';
import { LinearGradient } from 'expo-linear-gradient';

import { queryKeys } from '@/api/queryKeys';
import type { Post, ViewSource } from '@/api/types';
import { haptic } from '@/lib/haptics';
import { openFrom } from '@/lib/hero';
import { HOLD_MS, MENU_MS, usePreview } from '@/lib/preview';
import { usePostMenu } from '@/lib/usePostMenu';
import { usePullRefresh } from '@/lib/usePullRefresh';
import { useRetapScrollToTop } from '@/lib/useRetapScrollToTop';
import { colors, space } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

import { Icon } from './icons/Icon';
import { fetchMore, NextPage, type Paging } from './NextPage';
import { Photo } from './Photo';
import { formatCount } from './PostActions';
import { Text, Tap } from './ui';

const noRefresh = () => undefined;

const COLUMNS = 3;
export const GRID_GAP = 3;
const TILE_WIDTH = (Dimensions.get('window').width - GRID_GAP * (COLUMNS - 1)) / COLUMNS;
const TILE_HEIGHT = TILE_WIDTH * 1.25;

interface PostGridProps {
  posts: Post[];
  source: ViewSource;
  /** The query behind the grid, if it has more pages. */
  paging?: Paging;
  header?: ReactElement;
  empty?: ReactElement;
  /** What a tap opens, instead of the post alone. */
  onOpen?: (post: Post) => void;
  /** Reads the grid again, with it pull to refresh. Resolves once it has. */
  onRefresh?: () => unknown;
  /** For a grid that is the first scroll view of a page under a large title: iOS insets it. */
  insetUnderHeader?: boolean;
}

/** 3-column thumbnail grid (3px gaps, like count on each tile); tapping opens the post. */
export function PostGrid({
  posts,
  source,
  paging,
  header,
  empty,
  onOpen,
  onRefresh,
  insetUnderHeader,
}: PostGridProps) {
  const queryClient = useQueryClient();
  const list = useRef<FlashListRef<Post>>(null);
  useRetapScrollToTop(list);
  const reduceMotion = usePrefersReducedMotion();
  const preview = usePreview.getState;
  const openMenu = usePostMenu();
  // Held on after the post shows, the menu comes up under it.
  const menuTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const stopMenuTimer = () => {
    if (menuTimer.current) clearTimeout(menuTimer.current);
    menuTimer.current = null;
  };
  const pull = usePullRefresh(onRefresh ?? noRefresh);
  return (
    <FlashList
      ref={list}
      contentInsetAdjustmentBehavior={insetUnderHeader ? 'automatic' : undefined}
      data={posts}
      numColumns={COLUMNS}
      keyExtractor={(post) => post.id}
      ListHeaderComponent={header}
      ListEmptyComponent={empty}
      refreshing={onRefresh ? pull.refreshing : undefined}
      onRefresh={onRefresh ? pull.onRefresh : undefined}
      // New posts come in at the top, in sight: keeping the old first tile there would hide them.
      maintainVisibleContentPosition={{ disabled: true }}
      onEndReached={paging ? () => fetchMore(paging) : undefined}
      ListFooterComponent={
        paging && (paging.isFetchingNextPage || paging.isFetchNextPageError) ? (
          <NextPage
            loading={paging.isFetchingNextPage}
            onRetry={() => void paging.fetchNextPage()}
          />
        ) : null
      }
      onEndReachedThreshold={0.5}
      renderItem={({ item, index }) => (
        <Tap
          pressedOpacity={0.8}
          // Hold a tile to see its post; let go and it closes. Hold on and a menu comes up under
          // it (like, save, share, report): the post stays until the menu goes.
          delayLongPress={HOLD_MS}
          onLongPress={() => {
            haptic.tap();
            preview().open(item);
            stopMenuTimer();
            menuTimer.current = setTimeout(() => {
              menuTimer.current = null;
              haptic.select();
              preview().pin();
              openMenu(item, () => preview().release());
            }, MENU_MS);
          }}
          onPressOut={() => {
            stopMenuTimer();
            preview().close();
          }}
          accessibilityRole="button"
          accessibilityLabel={`${item.media.type === 'video' ? 'Video' : 'Image'}: ${item.caption}, ${item.counts.likes} likes`}
          onPress={(event) => {
            queryClient.setQueryData(queryKeys.post(item.id), item);
            // The tile grows into the post (the screens it opens fade in under it).
            openFrom(
              event,
              item.media.thumbnail_url,
              () => {
                if (onOpen) onOpen(item);
                else
                  router.push({ pathname: '/posts/[postId]', params: { postId: item.id, source } });
              },
              reduceMotion,
            );
          }}
          style={[
            styles.tile,
            index % COLUMNS !== 0 && styles.gapLeft,
            index >= COLUMNS && styles.gapTop,
          ]}
        >
          <Photo
            uri={item.media.thumbnail_url}
            recyclingKey={item.id}
            style={StyleSheet.absoluteFill}
          />
          <LinearGradient
            pointerEvents="none"
            colors={[colors.scrimClear, colors.scrim]}
            locations={[0, 0.6]}
            style={styles.scrim}
          />
          <View style={styles.likes}>
            <Icon name="heart" size={14} color={colors.text.onMedia} filled />
            <Text variant="caption" tone="onMedia">
              {formatCount(item.counts.likes)}
            </Text>
          </View>
        </Tap>
      )}
    />
  );
}

const styles = StyleSheet.create({
  tile: { width: TILE_WIDTH, height: TILE_HEIGHT, backgroundColor: colors.placeholder },
  gapLeft: { marginLeft: GRID_GAP },
  gapTop: { marginTop: GRID_GAP },
  scrim: { position: 'absolute', left: 0, right: 0, bottom: 0, height: 40 },
  likes: {
    position: 'absolute',
    left: space.sm,
    bottom: space.xs,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.xxs,
  },
});
