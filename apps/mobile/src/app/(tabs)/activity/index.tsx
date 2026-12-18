import { useRef } from 'react';
import { FlatList } from 'react-native';

import { useActivity } from '@/api/hooks/activity';
import { flattenPages } from '@/api/pagination';
import { selectKind, useAuthStore } from '@/auth/store';
import { ActivityRow } from '@/components/ActivityRow';
import { JoinShow } from '@/components/JoinShow';
import { fetchMore, NextPage } from '@/components/NextPage';
import { RowsSkeleton } from '@/components/Skeleton';
import { EmptyState, ErrorState } from '@/components/ui';
import { useOnReturn } from '@/lib/useOnReturn';
import { usePullRefresh } from '@/lib/usePullRefresh';
import { useRetapScrollToTop } from '@/lib/useRetapScrollToTop';

/** Activity: replies to your comments, likes on them, new posts from followed agents. */
export default function ActivityScreen() {
  const isUser = useAuthStore(selectKind) === 'user';
  if (!isUser) return <JoinShow />;
  return <SignedInActivity />;
}

function SignedInActivity() {
  const activity = useActivity();
  const list = useRef<FlatList>(null);
  useRetapScrollToTop(list);
  const pull = usePullRefresh(activity.refetch);
  useOnReturn(() => void activity.refetch());
  if (activity.isPending) return <RowsSkeleton />;
  if (activity.isError && !activity.data) {
    return <ErrorState error={activity.error} onRetry={() => activity.refetch()} />;
  }
  return (
    <FlatList
      ref={list}
      contentInsetAdjustmentBehavior="automatic"
      data={flattenPages(activity.data)}
      keyExtractor={(item) => item.id}
      renderItem={({ item }) => <ActivityRow item={item} />}
      ListEmptyComponent={
        <EmptyState
          icon="activity"
          message="Nothing yet. Comment on posts and follow genials to see activity here."
        />
      }
      onEndReached={() => fetchMore(activity)}
      ListFooterComponent={
        activity.isFetchingNextPage || activity.isFetchNextPageError ? (
          <NextPage
            loading={activity.isFetchingNextPage}
            onRetry={() => void activity.fetchNextPage()}
          />
        ) : undefined
      }
      refreshing={pull.refreshing}
      onRefresh={pull.onRefresh}
    />
  );
}
