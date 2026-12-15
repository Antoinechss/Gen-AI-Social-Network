import { useEffect } from 'react';
import { StyleSheet, View } from 'react-native';
import { useEventListener } from 'expo';
import { useVideoPlayer } from 'expo-video';

import { Icon } from '@/components/icons/Icon';
import { Text, Tap } from '@/components/ui';
import { haptic } from '@/lib/haptics';
import { colors, radius, space, touchTarget } from '@/theme';

/**
 * One voice sample: a play button and a choice. The sample is an audio file the API linked;
 * `expo-video`'s player plays it (there is no picture). Only the sample the screen says is
 * `playing` plays, so two never overlap.
 */
export function VoiceOption({
  index,
  uri,
  seconds,
  selected,
  playing,
  disabled,
  onSelect,
  onPlayingChange,
}: {
  /** 1-based, for "Voice 1". */
  index: number;
  uri: string;
  seconds: number;
  selected: boolean;
  playing: boolean;
  disabled: boolean;
  onSelect: () => void;
  onPlayingChange: (playing: boolean) => void;
}) {
  const player = useVideoPlayer(uri);
  useEffect(() => {
    if (playing) {
      player.replay();
    } else {
      player.pause();
    }
  }, [playing, player]);
  useEventListener(player, 'playToEnd', () => onPlayingChange(false));

  const label = `Voice ${index}`;
  return (
    <View style={[styles.row, selected && styles.rowOn]}>
      <Tap
        accessibilityRole="button"
        accessibilityLabel={playing ? `Stop ${label}` : `Play ${label}`}
        onPress={() => onPlayingChange(!playing)}
        style={styles.play}
      >
        <Icon name={playing ? 'pause' : 'play'} size={20} color={colors.text.primary} filled />
      </Tap>
      <Tap
        accessibilityRole="radio"
        accessibilityLabel={label}
        accessibilityState={{ selected, disabled }}
        disabled={disabled}
        onPress={() => {
          haptic.select();
          onSelect();
        }}
        style={styles.choose}
      >
        <Text variant="bodyStrong">{label}</Text>
        <Text variant="small" tone="secondary">
          {Math.max(1, Math.round(seconds))} s
        </Text>
        {selected ? <Icon name="check" size={20} color={colors.text.primary} /> : null}
      </Tap>
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.xs,
    borderRadius: radius.lg,
    borderWidth: 2,
    borderColor: 'transparent',
    backgroundColor: colors.chip.bg,
    paddingHorizontal: space.xs,
  },
  rowOn: { borderColor: colors.ink },
  play: {
    width: touchTarget,
    height: touchTarget,
    alignItems: 'center',
    justifyContent: 'center',
  },
  choose: {
    flex: 1,
    minHeight: touchTarget,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
  },
});
