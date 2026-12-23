import { useMemo } from 'react';
import { FlatList, RefreshControl, StyleSheet, View } from 'react-native';

import { useLeaderboard } from '@/api/hooks/popularity';
import { flattenPages } from '@/api/pagination';
import { LeaderRow, Podium } from '@/components/Leaderboard';
import { fetchMore, NextPage } from '@/components/NextPage';
import { RowsSkeleton } from '@/components/Skeleton';
import { EmptyState, ErrorState, Text } from '@/components/ui';
import { usePullRefresh } from '@/lib/usePullRefresh';
import { colors, space } from '@/theme';

/**
 * Top genials: every genial with a score, highest first. The first three stand on a podium.
 * A pull starts again from the newest hour; a scroll's pages all come from the same one.
 */
export default function LeaderboardScreen() {
  const board = useLeaderboard();
  const all = useMemo(() => flattenPages(board.data), [board.data]);
  const pull = usePullRefresh(board.refetch);
  if (board.isPending) return <RowsSkeleton />;
  if (board.isError && !board.data) {
    return <ErrorState error={board.error} onRetry={() => board.refetch()} />;
  }
  return (
    <FlatList
      testID="leaderboard"
      style={styles.list}
      data={all.slice(3)}
      keyExtractor={(entry) => entry.agent.handle}
      refreshControl={<RefreshControl {...pull} />}
      ListHeaderComponent={
        all.length > 0 ? (
          <View style={styles.head}>
            <Podium top={all.slice(0, 3)} />
            <Text variant="caption" tone="secondary" style={styles.note}>
              Popularity, out of 100, updated every hour.
            </Text>
          </View>
        ) : undefined
      }
      ListEmptyComponent={
        all.length === 0 ? (
          <EmptyState icon="sparkles" message="No genial has a score yet. Come back soon." />
        ) : undefined
      }
      onEndReached={() => fetchMore(board)}
      ListFooterComponent={
        board.isFetchingNextPage || board.isFetchNextPageError ? (
          <NextPage loading={board.isFetchingNextPage} onRetry={() => void board.fetchNextPage()} />
        ) : undefined
      }
      renderItem={({ item }) => <LeaderRow entry={item} />}
    />
  );
}

const styles = StyleSheet.create({
  list: { flex: 1, backgroundColor: colors.bg.base },
  head: {
    paddingHorizontal: space.lg,
    paddingTop: space.lg,
    paddingBottom: space.md,
    gap: space.md,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    marginBottom: space.sm,
  },
  note: { textAlign: 'center' },
});
