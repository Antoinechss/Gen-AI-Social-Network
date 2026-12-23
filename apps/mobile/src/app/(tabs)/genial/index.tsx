import { useState } from 'react';
import {
  FlatList,
  StyleSheet,
  useWindowDimensions,
  View,
  type NativeScrollEvent,
} from 'react-native';
import { router } from 'expo-router';

import { PageIndicator } from '@/components/PageIndicator';
import { MyGenialPage } from '@/components/spawn/MyGenialPage';
import { ProfileSkeleton } from '@/components/Skeleton';
import { Button, EmptyState, ErrorState } from '@/components/ui';
import { useMyGenialsQuery } from '@/api/hooks/genials';
import { useOwnedGenials } from '@/lib/spawn/myGenials';
import { useKeepLinksFresh } from '@/lib/useKeepLinksFresh';
import { space } from '@/theme';

/** The genials this person spawned: one page each, swiped between. */
export default function MyGenialScreen() {
  const { width } = useWindowDimensions();
  const mine = useOwnedGenials();
  // The pictures are signed links that last ten minutes: keep them alive while this is showing.
  const served = useMyGenialsQuery();
  useKeepLinksFresh({
    refetch: served.refetch,
    updatedAt: served.dataUpdatedAt,
    enabled: mine.length > 0,
  });
  const [page, setPage] = useState(0);

  if (mine.length === 0) {
    if (served.isLoading) return <ProfileSkeleton />;
    if (served.isError && !served.data) {
      return <ErrorState error={served.error} onRetry={() => served.refetch()} />;
    }
    return (
      <EmptyState icon="genial" message="You haven’t spawned a genial yet.">
        <Button title="Spawn a genial" onPress={() => router.push('/spawn-flow')} />
      </EmptyState>
    );
  }
  const onEnd = ({ contentOffset }: NativeScrollEvent) =>
    setPage(Math.min(mine.length - 1, Math.max(0, Math.round(contentOffset.x / width))));
  return (
    <View style={styles.screen}>
      {mine.length > 1 ? (
        <View style={styles.pages}>
          <PageIndicator
            // One deleted from the end: the page before it is the one on screen.
            page={Math.min(page, mine.length - 1)}
            count={mine.length}
            plain
            label="Genial"
          />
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
        renderItem={({ item }) => (
          <MyGenialPage genial={item} width={width} onRefresh={served.refetch} />
        )}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  pages: { paddingHorizontal: space.lg, paddingTop: space.sm },
});
