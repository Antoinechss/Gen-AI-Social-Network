import { useEffect } from 'react';
import { Image, StyleSheet, View } from 'react-native';
import { useEventListener } from 'expo';
import { useVideoPlayer, VideoView } from 'expo-video';

import type { Media, PostImage } from '@/api/types';
import { colors } from '@/theme';

import { PhotoCarousel } from './PhotoCarousel';

interface PostMediaProps {
  media: Media;
  /** The post is the one on screen: play the video. */
  active: boolean;
  /** Load the video (active or adjacent item); others show only the thumbnail. */
  preload: boolean;
  onProgress?: (position: number, duration: number) => void;
  /** A photo post's images; without them it shows `media`. */
  images?: PostImage[];
  onPage?: (index: number) => void;
}

export function PostMedia({ media, active, preload, onProgress, images, onPage }: PostMediaProps) {
  if (media.type === 'image' && images?.length) {
    return (
      <View style={styles.container}>
        <PhotoCarousel images={images} onPage={onPage ?? (() => undefined)} />
      </View>
    );
  }
  return (
    <View style={styles.container}>
      <Image
        source={{ uri: media.type === 'image' ? media.url : media.thumbnail_url }}
        style={StyleSheet.absoluteFill}
        resizeMode={media.type === 'image' ? 'contain' : 'cover'}
        accessibilityIgnoresInvertColors
      />
      {media.type === 'video' && preload ? (
        <VideoMedia url={media.url} active={active} onProgress={onProgress} />
      ) : null}
    </View>
  );
}

function VideoMedia({
  url,
  active,
  onProgress,
}: {
  url: string;
  active: boolean;
  onProgress?: (position: number, duration: number) => void;
}) {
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
    <VideoView
      player={player}
      style={StyleSheet.absoluteFill}
      contentFit="cover"
      nativeControls={false}
    />
  );
}

const styles = StyleSheet.create({
  container: { ...StyleSheet.absoluteFill, backgroundColor: colors.bg.media },
});
