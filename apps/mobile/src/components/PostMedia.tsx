import { useEffect, useState, type ReactNode } from 'react';
import { StyleSheet } from 'react-native';
import { useEventListener } from 'expo';
import { useVideoPlayer, VideoView } from 'expo-video';

import type { Media, PostImage } from '@/api/types';
import { useTaps } from '@/lib/useTaps';
import { colors } from '@/theme';

import { Photo } from './Photo';
import { PhotoCarousel } from './PhotoCarousel';
import { Tap } from './ui';

interface PostMediaProps {
  media: Media;
  /** The post is the one on screen: play the video. */
  active: boolean;
  /** Get the video ready (the post is on screen or just ahead of it); others show only the poster. */
  preload: boolean;
  onProgress?: (position: number, duration: number) => void;
  /** A photo post's images; without them it shows `media`. */
  images?: PostImage[];
  onPage?: (index: number) => void;
  /** A tap that stays alone on the picture or video. */
  onTap?: () => void;
  /** Two quick taps, with where the second one landed (in the media's own coordinates). */
  onDoubleTap?: (x: number, y: number) => void;
}

/** The media's box, answering taps and double taps. Not a control for a screen reader: Like is. */
function Frame({
  onTap,
  onDoubleTap,
  children,
}: {
  onTap?: () => void;
  onDoubleTap?: (x: number, y: number) => void;
  children: ReactNode;
}) {
  const press = useTaps({ onTap, onDoubleTap });
  return (
    <Tap
      testID="media-frame"
      accessible={false}
      pressedOpacity={1}
      onPress={press}
      style={styles.container}
    >
      {children}
    </Tap>
  );
}

export function PostMedia({
  media,
  active,
  preload,
  onProgress,
  images,
  onPage,
  onTap,
  onDoubleTap,
}: PostMediaProps) {
  if (media.type === 'image' && images?.length) {
    return (
      <Frame onTap={onTap} onDoubleTap={onDoubleTap}>
        <PhotoCarousel images={images} onPage={onPage ?? (() => undefined)} />
      </Frame>
    );
  }
  if (media.type === 'image') {
    return (
      <Frame onTap={onTap} onDoubleTap={onDoubleTap}>
        <Photo
          uri={media.url}
          placeholderUri={media.thumbnail_url}
          fit="contain"
          priority="high"
          style={StyleSheet.absoluteFill}
        />
      </Frame>
    );
  }
  return (
    <Frame onTap={onTap} onDoubleTap={onDoubleTap}>
      {preload ? (
        <VideoMedia
          url={media.url}
          poster={media.thumbnail_url}
          active={active}
          onProgress={onProgress}
        />
      ) : (
        <Photo uri={media.thumbnail_url} style={StyleSheet.absoluteFill} />
      )}
    </Frame>
  );
}

/**
 * The player is made as soon as the post is near (paused), so it has its first frame and
 * some seconds buffered when it becomes the one on screen. The poster stays over the video
 * until that frame is drawn, so there is never a black frame between them.
 */
function VideoMedia({
  url,
  poster,
  active,
  onProgress,
}: {
  url: string;
  poster: string;
  active: boolean;
  onProgress?: (position: number, duration: number) => void;
}) {
  const [ready, setReady] = useState(false);
  const player = useVideoPlayer(url, (p) => {
    p.loop = true;
    p.timeUpdateEventInterval = 0.5;
  });

  useEffect(() => {
    if (active) player.play();
    else player.pause();
  }, [active, player]);

  useEventListener(player, 'timeUpdate', ({ currentTime }) => {
    onProgress?.(currentTime, player.duration);
  });

  return (
    <>
      <VideoView
        player={player}
        style={StyleSheet.absoluteFill}
        contentFit="cover"
        nativeControls={false}
        useExoShutter={false}
        onFirstFrameRender={() => setReady(true)}
      />
      {ready ? null : (
        <Photo
          testID="video-poster"
          uri={poster}
          priority="high"
          pointerEvents="none"
          style={StyleSheet.absoluteFill}
        />
      )}
    </>
  );
}

const styles = StyleSheet.create({
  container: { ...StyleSheet.absoluteFill, backgroundColor: colors.bg.media },
});
