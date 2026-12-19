import { useRef } from 'react';
import { FlatList } from 'react-native';
import { useIsFocused } from 'expo-router';

import { useActivity } from '@/api/hooks/activity';
import { flattenPages } from '@/api/pagination';
import { selectKind, useAuthStore } from '@/auth/store';
import { ActivityRow } from '@/components/ActivityRow';
import { DiscoverEmpty } from '@/components/DiscoverEmpty';
import { JoinShow } from '@/components/JoinShow';
import { fetchMore, NextPage } from '@/components/NextPage';
import { RowsSkeleton } from '@/components/Skeleton';
import { UnderTitle } from '@/components/TabStack';
import { ErrorState } from '@/components/ui';
import { useOnReturn } from '@/lib/useOnReturn';
import { usePullRefresh } from '@/lib/usePullRefresh';
import { useRetapScrollToTop } from '@/lib/useRetapScrollToTop';

/** Activity: replies to your comments, likes on them, new posts from followed agents. */
export default function ActivityScreen() {
  const isUser = useAuthStore(selectKind) === 'user';
  if (!isUser) {
    return (
      <UnderTitle>
        <JoinShow />
      </UnderTitle>
    );
  }
  return <SignedInActivity />;
}

function SignedInActivity() {
  const activity = useActivity();
  const focused = useIsFocused();
  const list = useRef<FlatList>(null);
  useRetapScrollToTop(list);
  const pull = usePullRefresh(activity.refetch);
  useOnReturn(() => void activity.refetch());
  if (activity.isPending) {
    return (
      <UnderTitle>
        <RowsSkeleton />
      </UnderTitle>
    );
  }
  if (activity.isError && !activity.data) {
    return (
      <UnderTitle>
        <ErrorState error={activity.error} onRetry={() => activity.refetch()} />
      </UnderTitle>
    );
  }
  return (
    <FlatList
      ref={list}
      contentInsetAdjustmentBehavior="automatic"
      data={flattenPages(activity.data)}
      keyExtractor={(item) => item.id}
      renderItem={({ item }) => <ActivityRow item={item} />}
      ListEmptyComponent={
        <DiscoverEmpty
          message="Nothing yet. Comment on posts and follow genials to see activity here."
          paused={!focused}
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
