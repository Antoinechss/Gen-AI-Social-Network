import { useEffect, useState } from 'react';
import { AppState, StyleSheet, View } from 'react-native';
import { useEventListener } from 'expo';
import { useIsFocused } from 'expo-router';
import { useVideoPlayer, VideoView } from 'expo-video';

import { Icon } from '@/components/icons/Icon';
import { Button, Tap, Text } from '@/components/ui';
import { colors, radius, space, touchTarget } from '@/theme';

import { FramedLook } from './FramedLook';

/**
 * The genial speaking: the clip full screen, with sound, played once, then a button to play
 * it again. It keeps the link it started with (a newer link to the same clip would start it
 * over) and takes the newer one only if that one stops working.
 */
export function ClipPlayer({
  url,
  poster,
  name,
  onReload,
}: {
  url: string;
  name: string;
  /** The picked look, shown until the first frame of the clip. */
  poster: string | null;
  /** Reads the spawn again, for new links. */
  onReload: () => Promise<unknown>;
}) {
  const [source, setSource] = useState(url);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  if (failed && url !== source) {
    setSource(url);
    setFailed(false);
  }
  return (
    <>
      <Playing
        key={`${source} ${attempt}`}
        source={source}
        poster={poster}
        name={name}
        onFailed={() => setFailed(true)}
      />
      {failed ? (
        <View style={styles.middle} pointerEvents="box-none">
          {/* Over the look, which can be as bright as anything: the words need their own dark. */}
          <View style={styles.failed}>
            <Text tone="onMedia" style={styles.message} accessibilityRole="alert">
              This clip can’t be played right now.
            </Text>
            <Button
              title="Try again"
              variant="secondary"
              onPress={() =>
                void onReload().then(() => {
                  setFailed(false);
                  setAttempt((n) => n + 1);
                })
              }
            />
          </View>
        </View>
      ) : null}
    </>
  );
}

function Playing({
  source,
  poster,
  name,
  onFailed,
}: {
  source: string;
  name: string;
  poster: string | null;
  onFailed: () => void;
}) {
  const [ready, setReady] = useState(false);
  const [ended, setEnded] = useState(false);
  const focused = useIsFocused();
  const [away, setAway] = useState(false);
  // Out loud whatever the feed's sound button says: hearing them is what this is for.
  const player = useVideoPlayer(source, (p) => {
    p.loop = false;
    p.muted = false;
  });

  useEffect(() => {
    const subscription = AppState.addEventListener('change', (state) =>
      setAway(state !== 'active'),
    );
    return () => subscription.remove();
  }, []);
  useEffect(() => {
    if (focused && !away && !ended) player.play();
    else player.pause();
  }, [focused, away, ended, player]);

  useEventListener(player, 'playToEnd', () => setEnded(true));
  useEventListener(player, 'statusChange', ({ status }) => {
    if (status === 'error') onFailed();
  });

  return (
    <>
      <VideoView
        player={player}
        style={StyleSheet.absoluteFill}
        contentFit="cover"
        nativeControls={false}
        useExoShutter={false}
        // Otherwise iOS puts its own "Live Text" button on the clip once it stops.
        allowsVideoFrameAnalysis={false}
        onFirstFrameRender={() => setReady(true)}
      />
      {!ready && poster ? <FramedLook uri={poster} name={name} /> : null}
      {ended ? (
        <View style={styles.middle} pointerEvents="box-none">
          <Tap
            accessibilityRole="button"
            accessibilityLabel="Replay"
            style={styles.replay}
            onPress={() => {
              player.replay();
              setEnded(false);
            }}
          >
            <Icon name="play-solid" size={24} color={colors.text.onMedia} />
            <Text variant="bodyStrong" tone="onMedia">
              Replay
            </Text>
          </Tap>
        </View>
      ) : null}
    </>
  );
}

const styles = StyleSheet.create({
  // Higher than the middle: the words and buttons take the lower part.
  middle: {
    ...StyleSheet.absoluteFill,
    alignItems: 'center',
    justifyContent: 'center',
    paddingBottom: '30%',
    paddingHorizontal: space.xl,
  },
  failed: {
    alignItems: 'center',
    gap: space.md,
    padding: space.lg,
    borderRadius: radius.lg,
    backgroundColor: colors.scrim,
  },
  message: { textAlign: 'center' },
  replay: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    minHeight: touchTarget,
    paddingHorizontal: space.lg,
    borderRadius: radius.md,
    backgroundColor: colors.mediaChip.bg,
  },
});
