import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { AppState, StyleSheet, View } from 'react-native';
import { useEventListener } from 'expo';
import { useVideoPlayer, VideoView } from 'expo-video';

import type { Media, PostImage } from '@/api/types';
import { useSound } from '@/lib/sound';
import { useTaps } from '@/lib/useTaps';
import { cachedSource, START_EARLY } from '@/lib/video/cache';
import { useStall } from '@/lib/video/useStall';
import { colors } from '@/theme';
import { mediaShadow } from '@/theme/shadows';

import { GlassSurface } from './Glass';
import { Icon } from './icons/Icon';

import { Photo } from './Photo';
import { PhotoCarousel } from './PhotoCarousel';
import { Tap } from './ui';
import { VideoLoader, VideoRetry } from './VideoWait';

/** A video that plays once and then waits (a genial's intro), instead of looping. */
export interface PlayOnce {
  /** It has played to the end: it stays on its last frame. */
  ended: boolean;
  /** Goes up each time it is asked to play again, from the start. */
  replays: number;
  /** Its first frame is on screen. */
  onStart: () => void;
  onEnd: () => void;
}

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
  /** A tap that stays alone on a picture (a video pauses or plays instead). */
  onTap?: () => void;
  /** Two quick taps, with where the second one landed (in the media's own coordinates). */
  onDoubleTap?: (x: number, y: number) => void;
  once?: PlayOnce;
}

/**
 * The media's box, answering taps and double taps. A screen reader gets it only when it has a
 * `label` (a video's play and pause); liking has its own button.
 */
function Frame({
  onTap,
  onDoubleTap,
  label,
  children,
}: {
  onTap?: () => void;
  onDoubleTap?: (x: number, y: number) => void;
  label?: string;
  children: ReactNode;
}) {
  const press = useTaps({ onTap, onDoubleTap });
  return (
    <Tap
      testID="media-frame"
      accessible={label !== undefined}
      accessibilityRole={label === undefined ? undefined : 'button'}
      accessibilityLabel={label}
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
  once,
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
    <VideoPost
      media={media}
      active={active}
      preload={preload}
      onProgress={onProgress}
      onDoubleTap={onDoubleTap}
      once={once}
    />
  );
}

/**
 * A video post: one tap pauses it, another plays it again. Leaving it (another post, another
 * screen, the app put away) forgets the pause, so it is playing on the way back.
 */
function VideoPost({
  media,
  active,
  preload,
  onProgress,
  onDoubleTap,
  once,
}: Pick<PostMediaProps, 'media' | 'active' | 'preload' | 'onProgress' | 'onDoubleTap' | 'once'>) {
  const [paused, setPaused] = useState(false);
  if (paused && !active) setPaused(false);
  const toggle = useCallback(() => {
    if (active) setPaused((was) => !was);
  }, [active]);
  const resume = useCallback(() => setPaused(false), []);

  return (
    <>
      <Frame
        onTap={preload && !once?.ended ? toggle : undefined}
        onDoubleTap={onDoubleTap}
        label={once?.ended ? undefined : paused ? 'Play video' : 'Pause video'}
      >
        {preload ? (
          <VideoMedia
            url={media.url}
            poster={media.thumbnail_url}
            playing={active && !paused && !once?.ended}
            active={active}
            once={once}
            onReturn={resume}
            onProgress={onProgress}
          />
        ) : (
          <Photo uri={media.thumbnail_url} style={StyleSheet.absoluteFill} />
        )}
      </Frame>
      {paused ? (
        // Beside the box, not in it, so it can be drawn above the scrims.
        <View testID="video-paused" pointerEvents="none" style={styles.paused}>
          <GlassSurface radius={PAUSED_SIZE / 2} style={styles.pausedGlass}>
            <View style={mediaShadow.glassIcon}>
              <Icon name="play-solid" size={32} color={colors.text.onMedia} />
            </View>
          </GlassSurface>
        </View>
      ) : null}
    </>
  );
}

/** The player is a native object, set by writing to it (the linter can't tell it from state). */
function setMuted(player: { muted: boolean }, muted: boolean): void {
  player.muted = muted;
}

/**
 * The player is made as soon as the post is near (paused), so it has its first frame and
 * some seconds buffered when it becomes the one on screen. The poster stays over the video
 * until that frame is drawn, so there is never a black frame between them. It is read through
 * the video cache, and starts on a little buffer. If it is asked to play and does not, a loader
 * shows after 1 s and Retry after 15 s.
 */
function VideoMedia({
  url,
  poster,
  playing,
  active,
  onReturn,
  onProgress,
  once,
}: {
  once?: PlayOnce;
  url: string;
  poster: string;
  playing: boolean;
  active: boolean;
  /** The app came back to the front with this post on screen. */
  onReturn: () => void;
  onProgress?: (position: number, duration: number) => void;
}) {
  const [ready, setReady] = useState(false);
  const muted = useSound((s) => s.muted);
  const source = useMemo(() => cachedSource(url), [url]);
  const player = useVideoPlayer(source, (p) => {
    p.loop = !once;
    p.timeUpdateEventInterval = 0.5;
    p.bufferOptions = START_EARLY;
  });

  const [isPlaying, setIsPlaying] = useState(false);
  const [failed, setFailed] = useState(false);
  useEventListener(player, 'playingChange', ({ isPlaying: now }) => setIsPlaying(now));
  useEventListener(player, 'statusChange', ({ status }) => setFailed(status === 'error'));
  const { stall, restart } = useStall(playing && !isPlaying, failed);
  const retry = useCallback(() => {
    restart();
    setFailed(false);
    player
      .replaceAsync(source)
      .then(() => player.play())
      .catch(() => setFailed(true));
  }, [player, restart, source]);

  // Before playing, so a video never starts out loud when the sound is off.
  useEffect(() => setMuted(player, muted), [muted, player]);

  useEffect(() => {
    if (playing) player.play();
    else player.pause();
  }, [playing, player]);

  const replays = once?.replays ?? 0;
  useEffect(() => {
    if (replays > 0) player.replay();
  }, [replays, player]);
  useEventListener(player, 'playToEnd', () => once?.onEnd());
  const ended = once?.ended ?? false;

  // iOS pauses the video when the app is put away, and nothing else starts it again.
  useEffect(() => {
    if (!active) return;
    let away = false;
    const subscription = AppState.addEventListener('change', (state) => {
      if (state === 'background') away = true;
      else if (state === 'active' && away) {
        away = false;
        onReturn();
        if (!ended) player.play();
      }
    });
    return () => subscription.remove();
  }, [active, ended, onReturn, player]);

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
        // A video that stops would otherwise get iOS's "Live Text" button over it.
        allowsVideoFrameAnalysis={false}
        onFirstFrameRender={() => {
          setReady(true);
          once?.onStart();
        }}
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
      {stall === 'loading' ? <VideoLoader /> : null}
      {stall === 'retry' ? <VideoRetry onPress={retry} /> : null}
    </>
  );
}

const PAUSED_SIZE = 72;

const styles = StyleSheet.create({
  container: { ...StyleSheet.absoluteFill, backgroundColor: colors.bg.media },
  pausedGlass: { width: PAUSED_SIZE, height: PAUSED_SIZE },
  paused: {
    ...StyleSheet.absoluteFill,
    alignItems: 'center',
    justifyContent: 'center',
    zIndex: 1,
  },
});
