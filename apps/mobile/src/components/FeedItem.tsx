import { useCallback, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { LinearGradient } from 'expo-linear-gradient';

import { useSetReaction } from '@/api/hooks/posts';
import { currentReaction } from '@/api/postCache';
import type { Post, ViewSource } from '@/api/types';
import { useGate } from '@/auth/useGate';
import { colors } from '@/theme';
import { useViewTracking } from '@/views/useViewTracking';

import { HeartPop } from './HeartPop';
import { ImageViewer } from './ImageViewer';
import { PostMedia, type PlayOnce } from './PostMedia';
import { PostOverlay } from './PostOverlay';
import { SoundButton } from './SoundButton';

interface FeedItemProps {
  post: Post;
  height: number;
  active: boolean;
  preload: boolean;
  source: ViewSource;
  /** Room under the overlay for the home indicator, where no tab bar sits there. */
  bottomInset?: number;
  /** Plays the video once instead of looping (a genial's intro). */
  once?: PlayOnce;
  /** What a tap on the genial's name or picture does, instead of opening its profile. */
  onProfile?: () => void;
}

/** One full-screen post: media, scrims, overlay, and view-event tracking. */
export function FeedItem({
  post,
  height,
  active,
  preload,
  source,
  bottomInset,
  once,
  onProfile,
}: FeedItemProps) {
  const { onProgress } = useViewTracking({ post, active, source });
  // Kept with the post's id: the list reuses this component for other posts.
  const [seen, setSeen] = useState({ id: post.id, page: 0 });
  const page = seen.id === post.id ? seen.page : 0;

  // Two taps on the picture like the post (a post already liked just gets the heart).
  const gate = useGate();
  const reaction = useSetReaction();
  const [pops, setPops] = useState<{ key: number; x: number; y: number }[]>([]);
  const liked = currentReaction(post) === 'like';
  const like = useCallback(
    (x: number, y: number) =>
      gate('like', () => {
        setPops((all) => [...all, { key: Date.now() + all.length, x, y }]);
        if (!liked) reaction.mutate({ postId: post.id, reaction: 'like' });
      }),
    [gate, reaction, liked, post.id],
  );
  // A tap that stays alone on a photo opens it full screen, at the image on screen.
  const [viewing, setViewing] = useState<number | null>(null);
  const isPhoto = post.media.type === 'image';
  const photos = post.images?.length
    ? post.images.map((image, i) => ({ id: `${i}`, url: image.url, label: image.alt_text }))
    : [{ id: '0', url: post.media.url, label: post.caption }];
  const openViewer = useCallback(() => setViewing(page), [page]);
  const popDone = useCallback(
    (key: number) => setPops((all) => all.filter((p) => p.key !== key)),
    [],
  );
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
        onDoubleTap={like}
        onTap={isPhoto ? openViewer : undefined}
        once={once}
      />
      <MediaScrims />
      <PostOverlay
        post={post}
        active={active}
        page={page}
        bottomInset={bottomInset}
        onProfile={onProfile}
      />
      {post.media.type === 'video' ? <SoundButton /> : null}
      {viewing !== null ? (
        <ImageViewer
          images={photos}
          start={Math.min(viewing, photos.length - 1)}
          title={(index, total) => `Photo ${index + 1} of ${total}`}
          onClose={() => setViewing(null)}
        />
      ) : null}
      {pops.map((pop) => (
        <HeartPop key={pop.key} id={pop.key} x={pop.x} y={pop.y} onDone={popDone} />
      ))}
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
