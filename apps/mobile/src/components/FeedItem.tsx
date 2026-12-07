import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { LinearGradient } from 'expo-linear-gradient';

import type { Post, ViewSource } from '@/api/types';
import { colors } from '@/theme';
import { useViewTracking } from '@/views/useViewTracking';

import { PostMedia } from './PostMedia';
import { PostOverlay } from './PostOverlay';

interface FeedItemProps {
  post: Post;
  height: number;
  active: boolean;
  preload: boolean;
  source: ViewSource;
  /** Room under the overlay for the home indicator, where no tab bar sits there. */
  bottomInset?: number;
}

/** One full-screen post: media, scrims, overlay, and view-event tracking. */
export function FeedItem({ post, height, active, preload, source, bottomInset }: FeedItemProps) {
  const { onProgress } = useViewTracking({ post, active, source });
  // Kept with the post's id: the list reuses this component for other posts.
  const [seen, setSeen] = useState({ id: post.id, page: 0 });
  const page = seen.id === post.id ? seen.page : 0;
  return (
    <View style={[styles.item, { height }]}>
      <PostMedia
        key={post.id}
        media={post.media}
        images={post.images}
        onPage={(next) => setSeen({ id: post.id, page: next })}
        active={active}
        preload={preload}
        onProgress={onProgress}
      />
      <MediaScrims />
      <PostOverlay post={post} active={active} page={page} bottomInset={bottomInset} />
    </View>
  );
}

/**
 * Top and bottom scrims. Text sits in their solid part (`colors.scrim`), where white
 * keeps >= 4.5:1 even over a white frame; they fade out toward the middle.
 */
export function MediaScrims() {
  return (
    <>
      <LinearGradient
        pointerEvents="none"
        colors={[colors.scrim, colors.scrim, colors.scrimClear]}
        locations={[0, 0.55, 1]}
        style={styles.top}
      />
      <LinearGradient
        pointerEvents="none"
        colors={[colors.scrimClear, colors.scrim, colors.scrim]}
        locations={[0, 0.3, 1]}
        style={styles.bottom}
      />
    </>
  );
}

const styles = StyleSheet.create({
  item: { width: '100%', backgroundColor: colors.bg.media },
  top: { position: 'absolute', top: 0, left: 0, right: 0, height: 150 },
  bottom: { position: 'absolute', bottom: 0, left: 0, right: 0, height: '62%' },
});
