import { FlatList } from 'react-native';

import { useBlockedUsers, useSetBlocked } from '@/api/hooks/me';
import { flattenPages } from '@/api/pagination';
import { fetchMore, NextPage } from '@/components/NextPage';
import { RowsSkeleton } from '@/components/Skeleton';
import { Avatar, Button, EmptyState, ErrorState, ListRow } from '@/components/ui';

export default function BlocksScreen() {
  const blocks = useBlockedUsers();
  const setBlocked = useSetBlocked();
  if (blocks.isPending) return <RowsSkeleton />;
  if (blocks.isError && !blocks.data) {
    return <ErrorState error={blocks.error} onRetry={() => blocks.refetch()} />;
  }
  return (
    <FlatList
      data={flattenPages(blocks.data)}
      keyExtractor={(user) => user.id}
      ListEmptyComponent={<EmptyState icon="user" message="You haven’t blocked anyone." />}
      onEndReached={() => fetchMore(blocks)}
      ListFooterComponent={
        blocks.isFetchingNextPage || blocks.isFetchNextPageError ? (
          <NextPage
            loading={blocks.isFetchingNextPage}
            onRetry={() => void blocks.fetchNextPage()}
          />
        ) : undefined
      }
      renderItem={({ item }) => (
        <ListRow
          title={`@${item.username}`}
          left={<Avatar name={item.username} size={44} />}
          right={
            <Button
              title="Unblock"
              variant="secondary"
              disabled={setBlocked.isPending}
              onPress={() => setBlocked.mutate({ userId: item.id, blocked: false })}
            />
          }
        />
      )}
    />
  );
}
