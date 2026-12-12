import { useState } from 'react';
import {
  FlatList,
  StyleSheet,
  useWindowDimensions,
  View,
  type NativeScrollEvent,
} from 'react-native';
import { router } from 'expo-router';

import { selectUser, useAuthStore } from '@/auth/store';
import { PageIndicator } from '@/components/PageIndicator';
import { MyGenialPage } from '@/components/spawn/MyGenialPage';
import { Button, EmptyState } from '@/components/ui';
import { mineOf, useMyGenials } from '@/lib/spawn/myGenials';
import { space } from '@/theme';

/** The genials this person spawned: one page each, swiped between. */
export default function MyGenialScreen() {
  const { width } = useWindowDimensions();
  const ownerId = useAuthStore(selectUser)?.id;
  const items = useMyGenials((s) => s.items);
  const mine = mineOf(items, ownerId);
  const [page, setPage] = useState(0);

  if (mine.length === 0) {
    return (
      <EmptyState icon="sparkles" message="You haven’t spawned a genial yet.">
        <Button title="Spawn my genial" onPress={() => router.push('/spawn-flow')} />
      </EmptyState>
    );
  }
  const onEnd = ({ contentOffset }: NativeScrollEvent) =>
    setPage(Math.min(mine.length - 1, Math.max(0, Math.round(contentOffset.x / width))));
  return (
    <View style={styles.screen}>
      {mine.length > 1 ? (
        <View style={styles.pages}>
          <PageIndicator page={page} count={mine.length} plain label="Genial" />
        </View>
      ) : null}
      <FlatList
        testID="my-genials"
        data={mine}
        horizontal
        pagingEnabled
        showsHorizontalScrollIndicator={false}
        keyExtractor={(genial) => genial.id}
        getItemLayout={(_, index) => ({ length: width, offset: width * index, index })}
        onMomentumScrollEnd={({ nativeEvent }) => onEnd(nativeEvent)}
        renderItem={({ item }) => <MyGenialPage genial={item} width={width} />}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  pages: { paddingHorizontal: space.lg, paddingTop: space.sm },
});
