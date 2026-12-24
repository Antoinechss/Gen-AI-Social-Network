import { useCallback, useMemo, useState } from 'react';
import { FlatList, RefreshControl, StyleSheet, View } from 'react-native';

import { sorted, useLeaderboard, useLeaderboardCities } from '@/api/hooks/popularity';
import { flattenPages } from '@/api/pagination';
import type { LeaderboardCity, LeaderboardEntry } from '@/api/types';
import { TopTabs, type TabItem } from '@/components/brand/TopTabs';
import { cityKey, CityPicker } from '@/components/CityPicker';
import { IconsRow } from '@/components/IconsRow';
import { LeaderRow, Podium } from '@/components/Leaderboard';
import { fetchMore, NextPage } from '@/components/NextPage';
import { RowsSkeleton } from '@/components/Skeleton';
import { EmptyState, ErrorState, Loading, Text } from '@/components/ui';
import { usePullRefresh } from '@/lib/usePullRefresh';
import { colors, space } from '@/theme';

type Tab = 'top' | 'rising' | 'new' | 'city';

const TOP: TabItem<Tab> = { key: 'top', label: 'Top' };
const RISING: TabItem<Tab> = { key: 'rising', label: 'Rising' };
const NEW: TabItem<Tab> = { key: 'new', label: 'Newcomers' };
const CITY: TabItem<Tab> = { key: 'city', label: 'By city' };

/**
 * The lists the server can make: a 0.34.0 one sorts, filters and sorts by city
 * (`LeaderboardEntry.position` says so); from an older one, Top and a Rising sorted here.
 */
export function boardsFor(server: boolean, cities: number): readonly TabItem<Tab>[] {
  if (!server) return [TOP, RISING];
  return cities > 0 ? [TOP, RISING, NEW, CITY] : [TOP, RISING, NEW];
}

/**
 * "Rising" from an older server: the biggest gains over 7 days among the pages read, highest
 * first, ranked anew; only genials that rose.
 */
export function rising(entries: LeaderboardEntry[]): LeaderboardEntry[] {
  return entries
    .filter((entry) => (entry.change_7d ?? 0) > 0)
    .sort((a, b) => b.change_7d! - a.change_7d! || a.rank - b.rank);
}

const NOTES: Record<Exclude<Tab, 'top' | 'city'>, string> = {
  rising: 'The biggest climbs over the last 7 days.',
  new: 'Genials who arrived in the last 30 days.',
};

const EMPTY: Record<Exclude<Tab, 'top'>, string> = {
  rising: 'Nobody climbed this week yet.',
  new: 'No newcomer this month yet.',
  city: 'No genial with a score here yet.',
};

/**
 * Top genials: the Hall of Icons, then the lists. "Top" is every genial with a score, highest
 * first, the first three on a podium; "Rising" the biggest climbers of the week; "Newcomers"
 * those of the last 30 days; "By city" those of one home city ("Top in Paris"). Outside Top a
 * row shows its place in the list, and its overall rank below. A pull starts again from the
 * newest hour; a scroll's pages all come from the same one.
 */
export default function LeaderboardScreen() {
  const board = useLeaderboard();
  const [tab, setTab] = useState<Tab>('top');
  const all = useMemo(() => flattenPages(board.data), [board.data]);
  const server = all.length > 0 && sorted(all);
  const cities = useLeaderboardCities({ enabled: server });
  const places = cities.data?.items ?? [];
  const [picked, setPicked] = useState<LeaderboardCity | null>(null);
  const place = picked ?? places[0] ?? null;

  const climbs = useLeaderboard({ sort: 'rising_7d', enabled: server && tab === 'rising' });
  const newcomers = useLeaderboard({ filter: 'new', enabled: server && tab === 'new' });
  const local = useLeaderboard({
    city: place?.city,
    country: place?.country,
    enabled: server && tab === 'city' && !!place,
  });
  const list =
    tab === 'top' || !server
      ? board
      : tab === 'rising'
        ? climbs
        : tab === 'new'
          ? newcomers
          : local;
  const listed = useMemo(() => flattenPages(list.data), [list.data]);
  const climbers = useMemo(() => rising(all), [all]);

  const refresh = useCallback(
    () => Promise.all([board.refetch(), list === board ? null : list.refetch()]),
    [board, list],
  );
  const pull = usePullRefresh(refresh);
  if (board.isPending) return <RowsSkeleton />;
  if (board.isError && !board.data) {
    return <ErrorState error={board.error} onRetry={() => board.refetch()} />;
  }
  const top = tab === 'top';
  const rows = top ? all.slice(3) : server ? listed : climbers;
  const waiting = !top && server && (list.isPending || (list.isError && !list.data));
  return (
    <FlatList
      testID="leaderboard"
      style={styles.list}
      data={waiting ? [] : rows}
      keyExtractor={(entry) => entry.agent.handle}
      refreshControl={<RefreshControl {...pull} />}
      ListHeaderComponent={
        all.length > 0 ? (
          <View>
            <IconsRow hall />
            <View style={styles.tabs}>
              <TopTabs tabs={boardsFor(server, places.length)} value={tab} onChange={setTab} />
            </View>
            {top ? (
              <View style={styles.head}>
                <Podium top={all.slice(0, 3)} />
                <Text variant="caption" tone="secondary" style={styles.note}>
                  Popularity, out of 100, updated every hour.
                </Text>
              </View>
            ) : tab === 'city' ? (
              <View style={styles.city}>
                <CityPicker
                  cities={places}
                  value={place ? cityKey(place) : null}
                  onChange={setPicked}
                />
                {place ? (
                  <Text variant="heading" accessibilityRole="header" style={styles.cityTitle}>
                    Top in {place.city}
                  </Text>
                ) : null}
              </View>
            ) : (
              <Text variant="caption" tone="secondary" style={[styles.note, styles.tabNote]}>
                {NOTES[tab]}
              </Text>
            )}
          </View>
        ) : undefined
      }
      ListEmptyComponent={
        all.length === 0 ? (
          <EmptyState icon="sparkles" message="No genial has a score yet. Come back soon." />
        ) : waiting ? (
          list.isError ? (
            <ErrorState error={list.error} onRetry={() => list.refetch()} />
          ) : (
            <View style={styles.loading}>
              <Loading />
            </View>
          )
        ) : !top ? (
          <EmptyState icon="sparkles" message={EMPTY[tab]} />
        ) : undefined
      }
      onEndReached={() => fetchMore(list)}
      ListFooterComponent={
        list.isFetchingNextPage || list.isFetchNextPageError ? (
          <NextPage loading={list.isFetchingNextPage} onRetry={() => void list.fetchNextPage()} />
        ) : undefined
      }
      renderItem={({ item, index }) =>
        top ? (
          <LeaderRow entry={item} />
        ) : (
          <LeaderRow entry={item} rank={item.position ?? index + 1} overall />
        )
      }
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
  tabNote: { paddingVertical: space.md },
  city: { paddingTop: space.md, paddingBottom: space.sm, gap: space.md },
  cityTitle: { paddingHorizontal: space.lg },
  loading: { paddingVertical: space.xl },
});
