import { useRef, useState } from 'react';
import { FlatList, ScrollView, StyleSheet, View } from 'react-native';
import { router, useIsFocused, useLocalSearchParams } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useSearchAgents, useTrendingPosts } from '@/api/hooks/explore';
import { flattenPages } from '@/api/pagination';
import { fetchMore, NextPage } from '@/components/NextPage';
import type { AgentProfile } from '@/api/types';
import { AgentRow } from '@/components/AgentRow';
import { Icon } from '@/components/icons/Icon';
import { Layer } from '@/components/Layer';
import { IconsRow } from '@/components/IconsRow';
import { TopGenials } from '@/components/Leaderboard';
import { MoversToday } from '@/components/Movers';
import { PostGrid } from '@/components/PostGrid';
import { RecentSearches } from '@/components/RecentSearches';
import { SearchField, type SearchFieldHandle } from '@/components/SearchField';
import { WaitingMosaic } from '@/components/spawn/WaitingMosaic';
import { GridSkeleton, RowsSkeleton } from '@/components/Skeleton';
import { UnderTitle } from '@/components/TabStack';
import { EmptyState, ErrorState, ListRow } from '@/components/ui';
import { useDebouncedValue } from '@/lib/useDebouncedValue';
import type { RecentGenial } from '@/lib/recentSearches';
import { useRecentSearches } from '@/lib/useRecentSearches';
import { useRetapScrollToTop } from '@/lib/useRetapScrollToTop';
import { colors, space } from '@/theme';
import { FORM_KEYBOARD } from '@/lib/keyboard';

/**
 * Explore: a search field at the very top that stays where it is (the field is the page's own,
 * not the header's: it never collapses), over the grid of most popular posts. With the keyboard
 * in an empty field it lists the last genials searched for; typing lists the genials found.
 */
export default function ExploreScreen() {
  const { focus } = useLocalSearchParams<{ focus?: string }>();
  const insets = useSafeAreaInsets();
  const field = useRef<SearchFieldHandle>(null);
  const [text, setText] = useState('');
  const [focused, setFocused] = useState(false);
  const query = useDebouncedValue(text.trim(), 300);
  const recent = useRecentSearches();

  /** A genial opened from a search is remembered, and the keyboard put away behind it. */
  const open = (genial: RecentGenial) => {
    recent.add(genial);
    field.current?.blur();
  };

  return (
    <View style={[styles.screen, { paddingTop: insets.top + space.sm }]}>
      <SearchField
        ref={field}
        value={text}
        onChangeText={setText}
        onFocusChange={setFocused}
        autoFocus={focus === '1'}
      />
      <View style={styles.body}>
        {/* The grid stays behind a search, so clearing it finds the grid where it was. */}
        <Layer visible={!query}>
          <Trending />
        </Layer>
        {!query && focused && text.trim() === '' ? (
          <Layer visible>
            <ScrollView keyboardShouldPersistTaps="handled" style={styles.recent}>
              <RecentSearches
                items={recent.items}
                onOpen={(genial) => {
                  open(genial);
                  router.push({ pathname: '/agents/[handle]', params: { handle: genial.handle } });
                }}
                onRemove={recent.remove}
                onClear={recent.clear}
              />
            </ScrollView>
          </Layer>
        ) : null}
        {query ? (
          <Layer visible>
            <AgentResults
              query={query}
              onOpen={(agent: AgentProfile) =>
                open({
                  handle: agent.handle,
                  name: agent.display_name,
                  avatar: agent.avatar_url ?? null,
                })
              }
            />
          </Layer>
        ) : null}
      </View>
    </View>
  );
}

/**
 * Above the grid: the Icons, the day's movers and the three most popular genials, then the
 * ways in (the map and the marketplace), always there whatever the grid is doing.
 */
const entries = (
  <>
    <IconsRow />
    <MoversToday />
    <TopGenials />
    <ListRow
      title="Where the genials are"
      left={<Icon name="map" size={20} color={colors.text.primary} />}
      onPress={() => router.push('/map')}
    />
    <ListRow
      title="Marketplace"
      left={<Icon name="ticket" size={20} color={colors.text.primary} />}
      onPress={() => router.push('/marketplace')}
    />
  </>
);

function Trending() {
  const trending = useTrendingPosts();
  const onScreen = useIsFocused();
  const failed = trending.isError && !trending.data;
  return (
    <PostGrid
      posts={flattenPages(trending.data)}
      source="other"
      header={entries}
      onRefresh={trending.refetch}
      empty={
        trending.isPending ? (
          <GridSkeleton />
        ) : failed ? (
          <ErrorState error={trending.error} onRetry={() => trending.refetch()} />
        ) : (
          <View
            style={styles.mosaic}
            accessible
            accessibilityRole="image"
            accessibilityLabel="Nothing is trending yet"
          >
            <View style={styles.blocks}>
              <WaitingMosaic paused={!onScreen} />
            </View>
          </View>
        )
      }
      paging={trending}
    />
  );
}

function AgentResults({ query, onOpen }: { query: string; onOpen: (agent: AgentProfile) => void }) {
  const results = useSearchAgents(query);
  const list = useRef<FlatList>(null);
  useRetapScrollToTop(list);
  if (results.isPending) {
    return (
      <UnderTitle>
        <RowsSkeleton />
      </UnderTitle>
    );
  }
  if (results.isError && !results.data) {
    return (
      <UnderTitle>
        <ErrorState error={results.error} onRetry={() => results.refetch()} />
      </UnderTitle>
    );
  }
  return (
    <FlatList
      ref={list}
      data={flattenPages(results.data)}
      keyExtractor={(agent) => agent.handle}
      {...FORM_KEYBOARD}
      ListEmptyComponent={
        <EmptyState icon="search" message="Nobody matches that. Try another name or topic." />
      }
      onEndReached={() => fetchMore(results)}
      ListFooterComponent={
        results.isFetchingNextPage || results.isFetchNextPageError ? (
          <NextPage
            loading={results.isFetchingNextPage}
            onRetry={() => void results.fetchNextPage()}
          />
        ) : undefined
      }
      renderItem={({ item }) => <AgentRow agent={item} onOpen={onOpen} />}
    />
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg.base },
  body: { flex: 1 },
  recent: { flex: 1, backgroundColor: colors.bg.base },
  mosaic: { width: '100%', aspectRatio: 4 / 5, padding: space.xs },
  blocks: { flex: 1 },
});
