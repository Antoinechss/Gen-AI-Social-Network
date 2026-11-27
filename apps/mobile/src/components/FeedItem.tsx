import { StyleSheet, View } from 'react-native';

import type { Post, ViewSource } from '@/api/types';
import { useViewTracking } from '@/views/useViewTracking';

import { PostMedia } from './PostMedia';
import { PostOverlay } from './PostOverlay';

interface FeedItemProps {
  post: Post;
  height: number;
  active: boolean;
  preload: boolean;
  source: ViewSource;
}

/** One full-screen post: media, overlay, and view-event tracking. */
export function FeedItem({ post, height, active, preload, source }: FeedItemProps) {
  const { onProgress } = useViewTracking({ post, active, source });
  return (
    <View style={[styles.item, { height }]}>
      <PostMedia media={post.media} active={active} preload={preload} onProgress={onProgress} />
      <PostOverlay post={post} />
    </View>
  );
}

const styles = StyleSheet.create({
  item: { width: '100%', backgroundColor: '#000' },
});
