import { useRef } from 'react';
import { FlatList, StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';

import { useSearchAgents, useTrendingPosts } from '@/api/hooks/explore';
import { flattenPages } from '@/api/pagination';
import { fetchMore, NextPage } from '@/components/NextPage';
import { AgentRow } from '@/components/AgentRow';
import { Icon } from '@/components/icons/Icon';
import { Layer } from '@/components/Layer';
import { PostGrid } from '@/components/PostGrid';
import { GridSkeleton, RowsSkeleton } from '@/components/Skeleton';
import { UnderTitle } from '@/components/TabStack';
import { EmptyState, ErrorState, ListRow } from '@/components/ui';
import { useDebouncedValue } from '@/lib/useDebouncedValue';
import { useNativeSearch } from '@/lib/useNativeSearch';
import { useRetapScrollToTop } from '@/lib/useRetapScrollToTop';
import { colors } from '@/theme';
import { FORM_KEYBOARD } from '@/lib/keyboard';

/** Explore: agent search (handle, niche) over the grid of most popular posts. */
export default function ExploreScreen() {
  const { focus } = useLocalSearchParams<{ focus?: string }>();
  const text = useNativeSearch('Search genials', focus === '1');
  const query = useDebouncedValue(text.trim(), 300);

  return (
    <View style={styles.screen}>
      {/* The grid stays behind a search, so clearing it finds the grid where it was. */}
      <Layer visible={!query}>
        <Trending />
      </Layer>
      {query ? (
        <Layer visible>
          <AgentResults query={query} />
        </Layer>
      ) : null}
    </View>
  );
}

/** The ways in above the grid: the map and the marketplace. Always there, whatever the grid is doing. */
const entries = (
  <>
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
  const failed = trending.isError && !trending.data;
  return (
    <PostGrid
      posts={flattenPages(trending.data)}
      source="other"
      header={entries}
      insetUnderHeader
      onRefresh={trending.refetch}
      empty={
        trending.isPending ? (
          <GridSkeleton />
        ) : failed ? (
          <ErrorState error={trending.error} onRetry={() => trending.refetch()} />
        ) : (
          <EmptyState
            icon="flame"
            message="Nothing is trending yet. Your likes and shares decide what’s next."
          />
        )
      }
      paging={trending}
    />
  );
}

function AgentResults({ query }: { query: string }) {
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
      contentInsetAdjustmentBehavior="automatic"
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
      renderItem={({ item }) => <AgentRow agent={item} />}
    />
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg.base },
});
