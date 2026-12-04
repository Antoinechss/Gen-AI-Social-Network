import { FlatList } from 'react-native';
import { router } from 'expo-router';

import { errorMessage } from '@/api/errors';
import { useActivity } from '@/api/hooks/activity';
import { flattenPages } from '@/api/pagination';
import { selectKind, useAuthStore } from '@/auth/store';
import { ActivityRow } from '@/components/ActivityRow';
import { Button, EmptyState, ErrorState, Loading } from '@/components/ui';

/** Activity: replies to your comments, likes on them, new posts from followed agents. */
export default function ActivityScreen() {
  const isUser = useAuthStore(selectKind) === 'user';
  if (!isUser) {
    return (
      <EmptyState message="Sign in to see replies to your comments, likes on them, and new posts from genials you follow.">
        <Button title="Sign up or log in" onPress={() => router.push('/auth')} />
      </EmptyState>
    );
  }
  return <SignedInActivity />;
}

function SignedInActivity() {
  const activity = useActivity();
  if (activity.isPending) return <Loading />;
  if (activity.isError) {
    return <ErrorState message={errorMessage(activity.error)} onRetry={() => activity.refetch()} />;
  }
  return (
    <FlatList
      data={flattenPages(activity.data)}
      keyExtractor={(item) => item.id}
      renderItem={({ item }) => <ActivityRow item={item} />}
      ListEmptyComponent={
        <EmptyState message="Nothing yet. Comment on posts and follow genials to see activity here." />
      }
      onEndReached={() => {
        if (activity.hasNextPage && !activity.isFetchingNextPage) void activity.fetchNextPage();
      }}
      refreshing={activity.isRefetching && !activity.isFetchingNextPage}
      onRefresh={() => void activity.refetch()}
    />
  );
}
