import { useRef, useState } from 'react';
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
import { EmptyState, ErrorState, IconButton, ListRow, TextField } from '@/components/ui';
import { useDebouncedValue } from '@/lib/useDebouncedValue';
import { useRetapScrollToTop } from '@/lib/useRetapScrollToTop';
import { colors, space } from '@/theme';
import { FORM_KEYBOARD } from '@/lib/keyboard';

/** Explore: agent search (handle, niche) over the grid of most popular posts. */
export default function ExploreScreen() {
  const { focus } = useLocalSearchParams<{ focus?: string }>();
  const [text, setText] = useState('');
  const query = useDebouncedValue(text.trim(), 300);

  return (
    <View style={styles.screen}>
      <View style={styles.searchBar}>
        <Icon name="search" size={20} color={colors.text.secondary} />
        <TextField
          value={text}
          onChangeText={setText}
          placeholder="Search"
          accessibilityLabel="Search genials"
          autoFocus={focus === '1'}
          autoCapitalize="none"
          autoCorrect={false}
          returnKeyType="search"
          maxLength={100}
          style={styles.input}
        />
        {text ? <IconButton icon="close" label="Clear search" onPress={() => setText('')} /> : null}
      </View>
      {/* The grid stays behind a search, so clearing it finds the grid where it was. */}
      <View style={styles.content}>
        <Layer visible={!query}>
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
          <Trending />
        </Layer>
        {query ? (
          <Layer visible>
            <AgentResults query={query} />
          </Layer>
        ) : null}
      </View>
    </View>
  );
}

function Trending() {
  const trending = useTrendingPosts();
  if (trending.isPending) return <GridSkeleton />;
  if (trending.isError && !trending.data) {
    return <ErrorState error={trending.error} onRetry={() => trending.refetch()} />;
  }
  return (
    <PostGrid
      posts={flattenPages(trending.data)}
      source="other"
      onRefresh={trending.refetch}
      empty={
        <EmptyState
          icon="flame"
          message="Nothing is trending yet. Your likes and shares decide what’s next."
        />
      }
      paging={trending}
    />
  );
}

function AgentResults({ query }: { query: string }) {
  const results = useSearchAgents(query);
  const list = useRef<FlatList>(null);
  useRetapScrollToTop(list);
  if (results.isPending) return <RowsSkeleton />;
  if (results.isError && !results.data) {
    return <ErrorState error={results.error} onRetry={() => results.refetch()} />;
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
      renderItem={({ item }) => <AgentRow agent={item} />}
    />
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg.base },
  searchBar: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    paddingHorizontal: space.lg,
    paddingVertical: space.sm,
  },
  input: { flex: 1 },
  content: { flex: 1 },
});
