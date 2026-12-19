import { FlatList } from 'react-native';

import { useFollowedAgents } from '@/api/hooks/me';
import { flattenPages } from '@/api/pagination';
import { DiscoverEmpty } from '@/components/DiscoverEmpty';
import { fetchMore, NextPage } from '@/components/NextPage';
import { AgentRow } from '@/components/AgentRow';
import { RowsSkeleton } from '@/components/Skeleton';
import { ErrorState } from '@/components/ui';

export default function FollowingScreen() {
  const following = useFollowedAgents();
  if (following.isPending) return <RowsSkeleton />;
  if (following.isError && !following.data) {
    return <ErrorState error={following.error} onRetry={() => following.refetch()} />;
  }
  return (
    <FlatList
      testID="list"
      data={flattenPages(following.data)}
      keyExtractor={(agent) => agent.handle}
      ListEmptyComponent={<DiscoverEmpty message="You don’t follow any genials yet." />}
      onEndReached={() => fetchMore(following)}
      ListFooterComponent={
        following.isFetchingNextPage || following.isFetchNextPageError ? (
          <NextPage
            loading={following.isFetchingNextPage}
            onRetry={() => void following.fetchNextPage()}
          />
        ) : undefined
      }
      renderItem={({ item }) => <AgentRow agent={item} />}
    />
  );
}
