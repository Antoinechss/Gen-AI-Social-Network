import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, StyleSheet, useWindowDimensions, View } from 'react-native';
import { router, useIsFocused, useLocalSearchParams } from 'expo-router';
import Animated, {
  Easing,
  useAnimatedStyle,
  useSharedValue,
  withDelay,
  withTiming,
} from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { scheduleOnRN } from 'react-native-worklets';

import { useAgent } from '@/api/hooks/agents';
import { usePost } from '@/api/hooks/posts';
import { FeedItem } from '@/components/FeedItem';
import { FADE_MS, Grow, GROW_MS } from '@/components/HeroOverlay';
import { Icon } from '@/components/icons/Icon';
import { PullToClose } from '@/components/intro/PullToClose';
import { MediaStatusBar } from '@/components/MediaStatusBar';
import { Photo } from '@/components/Photo';
import { ErrorState, IconButton, Tap, Text } from '@/components/ui';
import { useWatchedIntros } from '@/lib/intro/watched';
import { useSound } from '@/lib/sound';
import { dimFor } from '@/lib/spawn/pinch';
import { colors, radius, space, touchTarget } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

/** How long the screen takes to fade when the X closes it. */
const CLOSE_MS = 160;

/**
 * A genial's intro video, full screen over its profile: it grows from the picture that was
 * tapped, plays once with sound, then offers Replay. Pulled down or closed with the X. The video
 * is a post underneath, so it is liked, commented and shared like any other.
 */
export default function IntroScreen() {
  const params = useLocalSearchParams<{
    handle: string;
    from?: string;
    x?: string;
    y?: string;
    width?: string;
    height?: string;
  }>();
  const { handle } = params;
  const agent = useAgent(handle);
  const intro = agent.data?.intro;
  const post = usePost(intro?.post_id ?? '');
  const focused = useIsFocused();
  const insets = useSafeAreaInsets();
  const window = useWindowDimensions();
  const reduceMotion = usePrefersReducedMotion();
  const mark = useWatchedIntros((s) => s.mark);

  // Where the picture was, read once. Without it (or with reduced motion) the route fades in.
  const [from] = useState(() => {
    const { x, y, width, height } = params;
    if (reduceMotion || x === undefined || !width || !height) return null;
    return { x: Number(x), y: Number(y), width: Number(width), height: Number(height) };
  });
  const [grown, setGrown] = useState(from === null);
  const growDone = useCallback(() => setGrown(true), []);

  // With sound, whatever the feed's button says; that choice comes back on the way out.
  useEffect(() => {
    const wasMuted = useSound.getState().muted;
    useSound.setState({ muted: false });
    return () => {
      if (wasMuted) useSound.setState({ muted: true });
    };
  }, []);

  const [playback, setPlayback] = useState({ ended: false, replays: 0 });
  const postId = intro?.post_id;
  const onStart = useCallback(() => {
    if (postId) void mark(postId);
  }, [mark, postId]);
  const onEnd = useCallback(() => setPlayback((was) => ({ ...was, ended: true })), []);
  const replay = () => setPlayback((was) => ({ ended: false, replays: was.replays + 1 }));

  const drag = useSharedValue(0);
  // 0 while the profile shows through, 1 once the intro has the screen.
  const behind = useSharedValue(from ? 0 : 1);
  const content = useSharedValue(from ? 0 : 1);
  const shown = useSharedValue(1);
  useEffect(() => {
    behind.set(withTiming(1, { duration: GROW_MS, easing: Easing.out(Easing.cubic) }));
    // Under the growing picture until it starts to fade away.
    content.set(withDelay(from ? GROW_MS - FADE_MS : 0, withTiming(1, { duration: 0 })));
  }, [behind, content, from]);
  const backdrop = useAnimatedStyle(() => ({
    opacity: behind.get() * shown.get() * dimFor(drag.get(), window.height),
  }));
  const contentStyle = useAnimatedStyle(() => ({ opacity: content.get() * shown.get() }));

  const leave = useCallback(() => {
    if (router.canGoBack()) router.back();
    else router.replace({ pathname: '/agents/[handle]', params: { handle } });
  }, [handle]);
  // Grown from the picture, the route has no transition of its own: fade before leaving.
  const close = () => {
    if (!from) return leave();
    shown.set(
      withTiming(0, { duration: CLOSE_MS }, (done) => {
        if (done) scheduleOnRN(leave);
      }),
    );
  };
  // From the profile it is right underneath; from My genials it is opened in its place.
  const toProfile = () => {
    if (params.from === 'profile') return close();
    leave();
    router.push({ pathname: '/agents/[handle]', params: { handle } });
  };

  const failed = (agent.isError && !agent.data) || (post.isError && !post.data);
  const gone = agent.data !== undefined && !intro;

  return (
    <View style={styles.screen}>
      <MediaStatusBar />
      <Animated.View
        pointerEvents="none"
        testID="intro-backdrop"
        style={[StyleSheet.absoluteFill, styles.backdrop, backdrop]}
      />
      <PullToClose drag={drag} onClose={leave}>
        <Animated.View style={[styles.fill, contentStyle]}>
          {failed ? (
            <ErrorState
              error={agent.error ?? post.error}
              onRetry={() => (agent.data ? post.refetch() : agent.refetch())}
              onMedia
            />
          ) : gone ? (
            <View style={styles.centre}>
              <Text tone="onMedia">This intro isn’t available.</Text>
            </View>
          ) : post.data && grown ? (
            <FeedItem
              post={post.data}
              height={window.height}
              active={focused}
              preload
              source="agent_profile"
              bottomInset={insets.bottom}
              once={{ ...playback, onStart, onEnd }}
              onProfile={toProfile}
            />
          ) : (
            // The first frame, until the post is read and the picture has landed: the video
            // view and its player are made then, not while the picture is still growing.
            <View style={styles.fill}>
              {intro ? <Photo uri={intro.thumbnail_url} style={StyleSheet.absoluteFill} /> : null}
              {grown ? (
                <View style={styles.centre}>
                  <ActivityIndicator color={colors.text.onMedia} />
                </View>
              ) : null}
            </View>
          )}
          {playback.ended && post.data ? (
            <View style={styles.middle} pointerEvents="box-none">
              <Tap
                accessibilityRole="button"
                accessibilityLabel="Replay"
                style={styles.replay}
                onPress={replay}
              >
                <Icon name="play-solid" size={24} color={colors.text.onMedia} />
                <Text variant="bodyStrong" tone="onMedia">
                  Replay
                </Text>
              </Tap>
            </View>
          ) : null}
          <IconButton
            icon="close"
            label="Close"
            color={colors.text.onMedia}
            onPress={close}
            style={[styles.close, { top: insets.top + space.xs }]}
          />
        </Animated.View>
      </PullToClose>
      {!grown && from && intro ? (
        <Grow hero={{ ...from, uri: intro.thumbnail_url }} onDone={growDone} />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  backdrop: { backgroundColor: colors.bg.media },
  fill: { flex: 1 },
  centre: { ...StyleSheet.absoluteFill, alignItems: 'center', justifyContent: 'center' },
  middle: { ...StyleSheet.absoluteFill, alignItems: 'center', justifyContent: 'center' },
  replay: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    minHeight: touchTarget,
    paddingHorizontal: space.lg,
    borderRadius: radius.md,
    backgroundColor: colors.mediaChip.bg,
  },
  close: {
    position: 'absolute',
    left: space.md,
    borderRadius: radius.md,
    backgroundColor: colors.mediaChip.bg,
  },
});
