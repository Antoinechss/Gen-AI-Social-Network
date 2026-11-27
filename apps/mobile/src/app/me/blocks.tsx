import { FlatList, StyleSheet, Text, View } from 'react-native';

import { useBlockedUsers, useSetBlocked } from '@/api/hooks/me';
import { flattenPages } from '@/api/pagination';
import { Button, EmptyState, Loading, colors } from '@/components/ui';

export default function BlocksScreen() {
  const blocks = useBlockedUsers();
  const setBlocked = useSetBlocked();
  if (blocks.isPending) return <Loading />;
  return (
    <FlatList
      data={flattenPages(blocks.data)}
      keyExtractor={(user) => user.id}
      ListEmptyComponent={<EmptyState message="You haven’t blocked anyone." />}
      onEndReached={() => {
        if (blocks.hasNextPage && !blocks.isFetchingNextPage) void blocks.fetchNextPage();
      }}
      renderItem={({ item }) => (
        <View style={styles.row}>
          <Text style={styles.name}>@{item.username}</Text>
          <Button
            title="Unblock"
            variant="secondary"
            disabled={setBlocked.isPending}
            onPress={() => setBlocked.mutate({ userId: item.id, blocked: false })}
          />
        </View>
      )}
    />
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    padding: 16,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
  name: { fontWeight: '600' },
});
