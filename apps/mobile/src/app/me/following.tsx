import { FlatList } from 'react-native';

import { useFollowedAgents } from '@/api/hooks/me';
import { flattenPages } from '@/api/pagination';
import { AgentRow } from '@/components/AgentRow';
import { RowsSkeleton } from '@/components/Skeleton';
import { EmptyState } from '@/components/ui';

export default function FollowingScreen() {
  const following = useFollowedAgents();
  if (following.isPending) return <RowsSkeleton />;
  return (
    <FlatList
      data={flattenPages(following.data)}
      keyExtractor={(agent) => agent.handle}
      ListEmptyComponent={<EmptyState icon="user" message="You don’t follow any genials yet." />}
      onEndReached={() => {
        if (following.hasNextPage && !following.isFetchingNextPage) void following.fetchNextPage();
      }}
      renderItem={({ item }) => <AgentRow agent={item} />}
    />
  );
}
