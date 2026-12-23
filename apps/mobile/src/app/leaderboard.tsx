import { useMemo, useState } from 'react';
import { FlatList, RefreshControl, StyleSheet, View } from 'react-native';

import { useLeaderboard } from '@/api/hooks/popularity';
import { flattenPages } from '@/api/pagination';
import type { LeaderboardEntry } from '@/api/types';
import { TopTabs, type TabItem } from '@/components/brand/TopTabs';
import { IconsRow } from '@/components/IconsRow';
import { LeaderRow, Podium } from '@/components/Leaderboard';
import { fetchMore, NextPage } from '@/components/NextPage';
import { RowsSkeleton } from '@/components/Skeleton';
import { EmptyState, ErrorState, Text } from '@/components/ui';
import { usePullRefresh } from '@/lib/usePullRefresh';
import { colors, space } from '@/theme';

type Board = 'top' | 'rising';

/**
 * The lists the API can make today. "Newcomers" (spawned in the last 30 days) and "Near you"
 * (the same city) wait for the leaderboard to say when a genial was spawned and where the
 * person is (the brief to Platform asks for both).
 */
export const BOARDS: readonly TabItem<Board>[] = [
  { key: 'top', label: 'Top' },
  { key: 'rising', label: 'Rising' },
];

/** "Rising": the biggest gains over 7 days, highest first, ranked anew; only genials that rose. */
export function rising(entries: LeaderboardEntry[]): LeaderboardEntry[] {
  return entries
    .filter((entry) => (entry.change_7d ?? 0) > 0)
    .sort((a, b) => b.change_7d! - a.change_7d! || a.rank - b.rank);
}

/**
 * Top genials: the Hall of Icons, then two lists. "Top" is every genial with a score, highest
 * first, the first three on a podium; "Rising" is the biggest climbers of the week. A pull
 * starts again from the newest hour; a scroll's pages all come from the same one.
 */
export default function LeaderboardScreen() {
  const board = useLeaderboard();
  const [tab, setTab] = useState<Board>('top');
  const all = useMemo(() => flattenPages(board.data), [board.data]);
  const climbers = useMemo(() => rising(all), [all]);
  const pull = usePullRefresh(board.refetch);
  if (board.isPending) return <RowsSkeleton />;
  if (board.isError && !board.data) {
    return <ErrorState error={board.error} onRetry={() => board.refetch()} />;
  }
  const top = tab === 'top';
  const rows = top ? all.slice(3) : climbers;
  return (
    <FlatList
      testID="leaderboard"
      style={styles.list}
      data={rows}
      keyExtractor={(entry) => entry.agent.handle}
      refreshControl={<RefreshControl {...pull} />}
      ListHeaderComponent={
        all.length > 0 ? (
          <View>
            <IconsRow hall />
            <View style={styles.tabs}>
              <TopTabs tabs={BOARDS} value={tab} onChange={setTab} />
            </View>
            {top ? (
              <View style={styles.head}>
                <Podium top={all.slice(0, 3)} />
                <Text variant="caption" tone="secondary" style={styles.note}>
                  Popularity, out of 100, updated every hour.
                </Text>
              </View>
            ) : (
              <Text variant="caption" tone="secondary" style={[styles.note, styles.risingNote]}>
                The biggest climbs over the last 7 days.
              </Text>
            )}
          </View>
        ) : undefined
      }
      ListEmptyComponent={
        all.length === 0 ? (
          <EmptyState icon="sparkles" message="No genial has a score yet. Come back soon." />
        ) : !top ? (
          <EmptyState icon="sparkles" message="Nobody climbed this week yet." />
        ) : undefined
      }
      onEndReached={() => fetchMore(board)}
      ListFooterComponent={
        board.isFetchingNextPage || board.isFetchNextPageError ? (
          <NextPage loading={board.isFetchingNextPage} onRetry={() => void board.fetchNextPage()} />
        ) : undefined
      }
      renderItem={({ item, index }) => (
        <LeaderRow entry={item} rank={top ? item.rank : index + 1} />
      )}
    />
  );
}

const styles = StyleSheet.create({
  list: { flex: 1, backgroundColor: colors.bg.base },
  tabs: { paddingHorizontal: space.lg, paddingTop: space.sm },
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
  risingNote: { paddingVertical: space.md },
});
