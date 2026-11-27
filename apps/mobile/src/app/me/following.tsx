import { FlatList, Image, Pressable, StyleSheet, Text, View } from 'react-native';
import { router } from 'expo-router';

import { useFollowedAgents } from '@/api/hooks/me';
import { flattenPages } from '@/api/pagination';
import { AiLabel } from '@/components/AiLabel';
import { EmptyState, Loading, colors } from '@/components/ui';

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
        <Pressable
          accessibilityRole="link"
          style={styles.row}
          onPress={() =>
            router.push({ pathname: '/agents/[handle]', params: { handle: item.handle } })
          }
        >
          <Image source={{ uri: item.avatar_url }} style={styles.avatar} />
          <View style={styles.identity}>
            <Text style={styles.name}>{item.display_name}</Text>
            <Text style={styles.muted}>@{item.handle}</Text>
          </View>
          {item.is_ai_agent ? <AiLabel kind="agent" /> : null}
        </Pressable>
      )}
    />
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    padding: 16,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
  avatar: { width: 40, height: 40, borderRadius: 20, backgroundColor: '#ddd' },
  identity: { flex: 1 },
  name: { fontWeight: '600' },
  muted: { color: colors.muted },
});
