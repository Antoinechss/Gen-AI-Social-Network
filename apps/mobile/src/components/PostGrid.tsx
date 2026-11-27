import type { ReactElement } from 'react';
import { Dimensions, Image, Pressable, StyleSheet } from 'react-native';
import { FlashList } from '@shopify/flash-list';
import { useQueryClient } from '@tanstack/react-query';
import { router } from 'expo-router';

import { queryKeys } from '@/api/queryKeys';
import type { Post, ViewSource } from '@/api/types';

const COLUMNS = 3;
const TILE = Dimensions.get('window').width / COLUMNS;

interface PostGridProps {
  posts: Post[];
  source: ViewSource;
  onEndReached?: () => void;
  header?: ReactElement;
  empty?: ReactElement;
}

/** Thumbnail grid; tapping opens the post full screen. */
export function PostGrid({ posts, source, onEndReached, header, empty }: PostGridProps) {
  const queryClient = useQueryClient();
  return (
    <FlashList
      data={posts}
      numColumns={COLUMNS}
      keyExtractor={(post) => post.id}
      ListHeaderComponent={header}
      ListEmptyComponent={empty}
      onEndReached={onEndReached}
      onEndReachedThreshold={0.5}
      renderItem={({ item }) => (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={item.caption}
          onPress={() => {
            queryClient.setQueryData(queryKeys.post(item.id), item);
            router.push({ pathname: '/posts/[postId]', params: { postId: item.id, source } });
          }}
        >
          <Image source={{ uri: item.media.thumbnail_url }} style={styles.tile} />
        </Pressable>
      )}
    />
  );
}

const styles = StyleSheet.create({
  tile: {
    width: TILE,
    height: TILE * 1.25,
    backgroundColor: '#ddd',
    borderWidth: 0.5,
    borderColor: '#fff',
  },
});
