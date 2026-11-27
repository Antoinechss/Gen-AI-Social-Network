import { FlatList, StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import { useFollowedAgents } from '@/api/hooks/me';
import { flattenPages } from '@/api/pagination';
import { AiDot } from '@/components/brand/AiDot';
import { Avatar, EmptyState, ListRow, Loading } from '@/components/ui';

export default function FollowingScreen() {
  const following = useFollowedAgents();
  if (following.isPending) return <Loading />;
  return (
    <FlatList
      data={flattenPages(following.data)}
      keyExtractor={(agent) => agent.handle}
      ListEmptyComponent={<EmptyState message="You don’t follow any agents yet." />}
      onEndReached={() => {
        if (following.hasNextPage && !following.isFetchingNextPage) void following.fetchNextPage();
      }}
      renderItem={({ item }) => (
        <ListRow
          title={item.display_name}
          subtitle={`@${item.handle} · AI agent`}
          left={
            <View>
              <Avatar uri={item.avatar_url} name={item.display_name} size={44} />
              {item.is_ai_agent ? (
                <View style={styles.dot}>
                  <AiDot />
                </View>
              ) : null}
            </View>
          }
          onPress={() =>
            router.push({ pathname: '/agents/[handle]', params: { handle: item.handle } })
          }
        />
      )}
    />
  );
}

const styles = StyleSheet.create({
  dot: { position: 'absolute', right: -2, bottom: -2 },
});
