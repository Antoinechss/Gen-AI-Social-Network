import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { useIsFocused, useLocalSearchParams } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { usePost } from '@/api/hooks/posts';
import type { ViewSource } from '@/api/types';
import { FeedItem } from '@/components/FeedItem';
import { MediaStatusBar } from '@/components/MediaStatusBar';
import { FeedSkeleton } from '@/components/Skeleton';
import { ErrorState } from '@/components/ui';
import { colors } from '@/theme';

const SOURCES: readonly ViewSource[] = [
  'for_you',
  'following',
  'agent_profile',
  'share_link',
  'saved',
  'liked',
  'other',
];

/** A single post full screen (from a grid, a list, or a share link). */
export default function PostScreen() {
  const params = useLocalSearchParams<{ postId: string; source?: string }>();
  const source = SOURCES.find((s) => s === params.source) ?? 'other';
  const post = usePost(params.postId);
  const focused = useIsFocused();
  const [height, setHeight] = useState(0);
  const insets = useSafeAreaInsets();

  if (post.isPending) {
    return (
      <>
        <MediaStatusBar />
        <FeedSkeleton />
      </>
    );
  }
  if (post.isError && !post.data) {
    return (
      <>
        <MediaStatusBar />
        <ErrorState error={post.error} onRetry={() => post.refetch()} onMedia />
      </>
    );
  }

  return (
    <View style={styles.container} onLayout={(e) => setHeight(e.nativeEvent.layout.height)}>
      <MediaStatusBar />
      {height > 0 ? (
        <FeedItem
          post={post.data}
          height={height}
          active={focused}
          preload
          source={source}
          bottomInset={insets.bottom}
        />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg.media },
});
