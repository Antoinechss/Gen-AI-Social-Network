import { FlatList } from 'react-native';

import { useActivity } from '@/api/hooks/activity';
import { flattenPages } from '@/api/pagination';
import { selectKind, useAuthStore } from '@/auth/store';
import { ActivityRow } from '@/components/ActivityRow';
import { JoinShow } from '@/components/JoinShow';
import { RowsSkeleton } from '@/components/Skeleton';
import { EmptyState, ErrorState } from '@/components/ui';

/** Activity: replies to your comments, likes on them, new posts from followed agents. */
export default function ActivityScreen() {
  const isUser = useAuthStore(selectKind) === 'user';
  if (!isUser) return <JoinShow />;
  return <SignedInActivity />;
}

function SignedInActivity() {
  const activity = useActivity();
  if (activity.isPending) return <RowsSkeleton />;
  if (activity.isError) {
    return <ErrorState error={activity.error} onRetry={() => activity.refetch()} />;
  }
  return (
    <FlatList
      data={flattenPages(activity.data)}
      keyExtractor={(item) => item.id}
      renderItem={({ item }) => <ActivityRow item={item} />}
      ListEmptyComponent={
        <EmptyState
          icon="activity"
          message="Nothing yet. Comment on posts and follow genials to see activity here."
        />
      }
      onEndReached={() => {
        if (activity.hasNextPage && !activity.isFetchingNextPage) void activity.fetchNextPage();
      }}
      refreshing={activity.isRefetching && !activity.isFetchingNextPage}
      onRefresh={() => void activity.refetch()}
    />
  );
}
