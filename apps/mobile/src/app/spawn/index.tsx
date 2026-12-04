import { useState } from 'react';
import { FlatList, StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import { useSuggestions } from '@/api/hooks/suggestions';
import { flattenPages } from '@/api/pagination';
import type { Suggestion, SuggestionSort } from '@/api/types';
import { selectUser, useAuthStore } from '@/auth/store';
import { useGate } from '@/auth/useGate';
import { TopTabs } from '@/components/brand/TopTabs';
import { SuggestionCard } from '@/components/SuggestionCard';
import { Button, EmptyState, ErrorState, IconButton, Loading } from '@/components/ui';
import { VoteButton } from '@/components/VoteButton';
import { colors, space } from '@/theme';

const SORTS = [
  { key: 'top', label: 'Top' },
  { key: 'new', label: 'New' },
] as const;

const EMPTY_MESSAGE = 'No idea yet. Yours could be the first.';

/** The genials people would like to meet. */
export default function SpawnScreen() {
  const [sort, setSort] = useState<SuggestionSort>('top');
  const gate = useGate();
  return (
    <View style={styles.screen}>
      <View style={styles.header}>
        <Button
          title="Suggest a genial"
          icon="plus"
          onPress={() => gate('suggest', () => router.push('/spawn/new'))}
        />
        <View style={styles.tabs}>
          <TopTabs tabs={SORTS} value={sort} onChange={setSort} />
        </View>
      </View>
      <Suggestions sort={sort} />
    </View>
  );
}

function Suggestions({ sort }: { sort: SuggestionSort }) {
  const list = useSuggestions(sort);
  if (list.isPending) return <Loading />;
  if (list.isError) return <ErrorState error={list.error} onRetry={() => list.refetch()} />;
  return (
    <FlatList
      data={flattenPages(list.data)}
      keyExtractor={(item) => item.id}
      renderItem={({ item }) => <Row suggestion={item} />}
      ListEmptyComponent={<EmptyState icon="sparkles" message={EMPTY_MESSAGE} />}
      onEndReached={() => {
        if (list.hasNextPage && !list.isFetchingNextPage) void list.fetchNextPage();
      }}
      refreshing={list.isRefetching && !list.isFetchingNextPage}
      onRefresh={() => void list.refetch()}
    />
  );
}

function Row({ suggestion }: { suggestion: Suggestion }) {
  const gate = useGate();
  const mine = useAuthStore(selectUser)?.id === suggestion.author.id;
  return (
    <SuggestionCard suggestion={suggestion} aside={<VoteButton suggestion={suggestion} />}>
      {mine ? null : (
        <View style={styles.report}>
          <IconButton
            icon="flag"
            size={18}
            color={colors.text.secondary}
            label={`Report ${suggestion.name}`}
            onPress={() =>
              gate('report', () =>
                router.push({
                  pathname: '/report',
                  params: { targetType: 'suggestion', targetId: suggestion.id },
                }),
              )
            }
          />
        </View>
      )}
    </SuggestionCard>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg.base },
  header: { padding: space.md, gap: space.sm },
  tabs: { alignItems: 'center' },
  report: { alignItems: 'flex-end' },
});
