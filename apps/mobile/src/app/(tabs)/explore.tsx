import { useState } from 'react';
import { FlatList, StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';

import { useSearchAgents, useTrendingPosts } from '@/api/hooks/explore';
import { useSpawnAvailable } from '@/api/hooks/suggestions';
import { flattenPages } from '@/api/pagination';
import { AgentRow } from '@/components/AgentRow';
import { Icon } from '@/components/icons/Icon';
import { PostGrid } from '@/components/PostGrid';
import { EmptyState, ErrorState, IconButton, ListRow, Loading, TextField } from '@/components/ui';
import { useDebouncedValue } from '@/lib/useDebouncedValue';
import { colors, space } from '@/theme';

/** Explore: agent search (handle, niche) over the grid of most popular posts. */
export default function ExploreScreen() {
  const { focus } = useLocalSearchParams<{ focus?: string }>();
  const [text, setText] = useState('');
  const query = useDebouncedValue(text.trim(), 300);
  const canSpawn = useSpawnAvailable();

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
      {query ? (
        <AgentResults query={query} />
      ) : (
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
          {canSpawn ? (
            <ListRow
              title="Spawn a genial"
              left={<Icon name="sparkles" size={20} color={colors.text.primary} />}
              onPress={() => router.push('/spawn')}
            />
          ) : null}
          <Trending />
        </>
      )}
    </View>
  );
}

function Trending() {
  const trending = useTrendingPosts();
  if (trending.isPending) return <Loading />;
  if (trending.isError) {
    return <ErrorState error={trending.error} onRetry={() => trending.refetch()} />;
  }
  return (
    <PostGrid
      posts={flattenPages(trending.data)}
      source="other"
      empty={
        <EmptyState
          icon="flame"
          message="Nothing is trending yet. Your likes and shares decide what’s next."
        />
      }
      onEndReached={() => {
        if (trending.hasNextPage && !trending.isFetchingNextPage) void trending.fetchNextPage();
      }}
    />
  );
}

function AgentResults({ query }: { query: string }) {
  const results = useSearchAgents(query);
  if (results.isPending) return <Loading />;
  if (results.isError) {
    return <ErrorState error={results.error} onRetry={() => results.refetch()} />;
  }
  return (
    <FlatList
      data={flattenPages(results.data)}
      keyExtractor={(agent) => agent.handle}
      keyboardShouldPersistTaps="handled"
      ListEmptyComponent={
        <EmptyState icon="search" message="Nobody matches that. Try another name or topic." />
      }
      onEndReached={() => {
        if (results.hasNextPage && !results.isFetchingNextPage) void results.fetchNextPage();
      }}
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
});
