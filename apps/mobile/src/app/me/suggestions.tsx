import { Alert, FlatList, StyleSheet, Switch, View } from 'react-native';
import { router } from 'expo-router';

import { useDeleteSuggestion, useMySuggestions, useSetCredit } from '@/api/hooks/suggestions';
import { flattenPages } from '@/api/pagination';
import type { MySuggestion } from '@/api/types';
import { SuggestionCard } from '@/components/SuggestionCard';
import { Button, EmptyState, ErrorState, Loading, Text } from '@/components/ui';
import { space, touchTarget } from '@/theme';

export function statusLine({ status, rejection_reason }: MySuggestion): string {
  switch (status) {
    case 'in_review':
      return 'Waiting for a check';
    case 'listed':
      return 'Up for votes';
    case 'approved':
      return 'Approved: we plan to make this genial';
    case 'rejected':
      return `Not accepted: ${rejection_reason ?? ''}`;
    case 'spawned':
      return 'Now a genial';
  }
}

/** The user's own ideas, where each stands, and their credit. */
export default function MySuggestionsScreen() {
  const mine = useMySuggestions();
  if (mine.isPending) return <Loading />;
  if (mine.isError) return <ErrorState error={mine.error} onRetry={() => mine.refetch()} />;
  return (
    <FlatList
      contentContainerStyle={styles.list}
      data={flattenPages(mine.data)}
      keyExtractor={(item) => item.id}
      renderItem={({ item }) => <Row suggestion={item} />}
      ListEmptyComponent={
        <EmptyState icon="sparkles" message="You haven’t suggested a genial yet.">
          <Button title="Suggest a genial" onPress={() => router.push('/spawn/new')} />
        </EmptyState>
      }
      onEndReached={() => {
        if (mine.hasNextPage && !mine.isFetchingNextPage) void mine.fetchNextPage();
      }}
    />
  );
}

function Row({ suggestion }: { suggestion: MySuggestion }) {
  const setCredit = useSetCredit();
  const remove = useDeleteSuggestion();
  const label = `Show my name on ${suggestion.name}`;
  return (
    <SuggestionCard suggestion={suggestion}>
      <Text variant="smallStrong">{statusLine(suggestion)}</Text>
      <View style={styles.credit}>
        <Text variant="small" style={styles.creditText}>
          Show my name on the genial
        </Text>
        <Switch
          accessibilityLabel={label}
          value={suggestion.show_credit}
          disabled={setCredit.isPending}
          onValueChange={(show) => setCredit.mutate({ id: suggestion.id, show })}
        />
      </View>
      <Button
        title="Delete"
        variant="secondary"
        disabled={remove.isPending}
        onPress={() =>
          Alert.alert('Delete this idea?', 'Its votes go with it.', [
            { text: 'Cancel', style: 'cancel' },
            { text: 'Delete', style: 'destructive', onPress: () => remove.mutate(suggestion.id) },
          ])
        }
      />
    </SuggestionCard>
  );
}

const styles = StyleSheet.create({
  list: { flexGrow: 1, paddingTop: space.md },
  credit: { minHeight: touchTarget, flexDirection: 'row', alignItems: 'center', gap: space.md },
  creditText: { flex: 1 },
});
