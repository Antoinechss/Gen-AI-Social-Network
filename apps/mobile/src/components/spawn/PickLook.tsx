import { useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { FadeInDown } from 'react-native-reanimated';

import type { Spawn } from '@/api/types';
import { Button, Text, Tap } from '@/components/ui';
import { haptic } from '@/lib/haptics';
import { colors, radius, space } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

import { LookImage } from './LookImage';
import { LookViewer } from './LookViewer';
import { VoiceOption } from './VoiceOption';

/**
 * Three looks and three voices: pick one of each, or ask for new looks (the voices stay, up
 * to `tries_max` sets in all) or for new voices (the looks stay, `new_voices_left` times). `error`
 * is what the last call said, if it failed. A `clip` spawn (ADR 0051) picks the look alone here:
 * its voice comes afterwards, in a clip made from that look.
 */
export function PickLook({
  spawn,
  busy,
  error,
  voicesUnchanged,
  onTryAgain,
  onNewVoices,
  onConfirm,
  onPickLook,
}: {
  spawn: Spawn;
  /** A call is in flight: nothing can be changed. */
  busy: boolean;
  error: string | null;
  /** New voices were asked for and the spawn came back with the ones it had. */
  voicesUnchanged: boolean;
  onTryAgain: () => void;
  onNewVoices: () => void;
  onConfirm: (pick: { look_id: string; voice_id: string }) => void;
  /** A `clip` spawn: only the look is picked here, the genial speaks afterwards. */
  onPickLook: (lookId: string) => void;
}) {
  const clip = spawn.voice_kind === 'clip';
  const [look, setLook] = useState<string | null>(null);
  const [voice, setVoice] = useState<string | null>(null);
  const [playing, setPlaying] = useState<string | null>(null);
  // The look open full screen, by position.
  const [viewing, setViewing] = useState<number | null>(null);
  // New looks have new ids: a pick of an old one no longer counts.
  const lookId = spawn.looks.some((l) => l.id === look) ? look : null;
  const voiceId = spawn.voices.some((v) => v.id === voice) ? voice : null;
  const left = spawn.tries_max - spawn.tries_used;
  const reduceMotion = usePrefersReducedMotion();
  const expires = spawn.expires_at ? new Date(spawn.expires_at) : null;

  return (
    <ScrollView contentContainerStyle={styles.container}>
      <View style={styles.column}>
        <Text variant="title" accessibilityRole="header">
          {clip ? `Pick ${spawn.name}’s look` : `Pick ${spawn.name}’s look and voice`}
        </Text>
        <Text tone="secondary">
          {clip
            ? `Tap a look to see it full screen. Then you’ll hear ${spawn.name} speak.`
            : 'Tap a look to see it full screen, then choose the voice.'}
        </Text>
        <View style={styles.row}>
          {spawn.looks.map((candidate, i) => {
            const on = candidate.id === lookId;
            return (
              <Tap
                key={candidate.id}
                accessibilityRole="button"
                accessibilityLabel={`Look ${i + 1}`}
                accessibilityHint="Opens it full screen"
                accessibilityState={{ selected: on, disabled: busy }}
                disabled={busy}
                // The three looks arrive one after the other.
                entering={reduceMotion ? undefined : FadeInDown.delay(i * 110).duration(320)}
                onPress={() => setViewing(i)}
                style={[styles.option, on && styles.optionOn, busy && styles.busy]}
              >
                <LookImage uri={candidate.image_url} label={`Look ${i + 1}`} />
              </Tap>
            );
          })}
        </View>
        {clip ? null : (
          <>
            <View style={styles.voices} accessibilityRole="radiogroup">
              {spawn.voices.map((candidate, i) => (
                <VoiceOption
                  key={candidate.id}
                  index={i + 1}
                  uri={candidate.audio_url}
                  seconds={candidate.duration_s}
                  selected={candidate.id === voiceId}
                  playing={playing === candidate.id}
                  disabled={busy}
                  onSelect={() => setVoice(candidate.id)}
                  onPlayingChange={(on) => setPlaying(on ? candidate.id : null)}
                />
              ))}
            </View>
            {spawn.new_voices_left > 0 ? (
              <View style={styles.newVoices}>
                <Button
                  title="Try new voices"
                  variant="secondary"
                  disabled={busy}
                  onPress={onNewVoices}
                />
                <Text variant="small" tone="secondary">
                  {spawn.new_voices_left === 1
                    ? '1 try left for new voices. The looks stay the same.'
                    : `${spawn.new_voices_left} tries left for new voices. The looks stay the same.`}
                </Text>
              </View>
            ) : null}
          </>
        )}
        {voicesUnchanged ? (
          <Text variant="small" accessibilityLiveRegion="polite">
            The voices could not be changed this time. These are the ones you had.
          </Text>
        ) : null}
        {error ? (
          <Text variant="small" accessibilityLiveRegion="polite">
            {error}
          </Text>
        ) : null}
        <Button
          title={busy ? 'One moment…' : clip ? 'Use this look' : 'Use this look and voice'}
          disabled={lookId === null || (!clip && voiceId === null) || busy}
          onPress={() => {
            if (!lookId) return;
            if (clip) {
              haptic.success();
              onPickLook(lookId);
            } else if (voiceId) {
              haptic.success();
              onConfirm({ look_id: lookId, voice_id: voiceId });
            }
          }}
        />
        {clip ? (
          <Text variant="small" tone="secondary">
            The look is final once you use it.
          </Text>
        ) : null}
        <Button
          title="Try new looks"
          variant="secondary"
          disabled={left <= 0 || busy}
          onPress={onTryAgain}
        />
        <Text variant="small" tone="secondary" accessibilityLiveRegion="polite">
          {left > 0
            ? `${left} ${left === 1 ? 'try' : 'tries'} left.${clip ? '' : ' The voices stay the same.'}`
            : 'No tries left. Pick one of these.'}
        </Text>
        {expires ? (
          <Text variant="small" tone="secondary">
            Choose by {expires.toLocaleDateString()} {expires.toLocaleTimeString()}, or the spawn
            expires.
          </Text>
        ) : null}
      </View>
      {viewing !== null ? (
        <LookViewer
          looks={spawn.looks}
          start={viewing}
          chosenId={lookId}
          onChoose={(id) => {
            haptic.select();
            setLook(id);
            setViewing(null);
          }}
          onClose={() => setViewing(null)}
        />
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { padding: space.lg, paddingBottom: space.xxl },
  column: { width: '100%', maxWidth: 560, alignSelf: 'center', gap: space.lg },
  row: { flexDirection: 'row', gap: space.sm },
  voices: { gap: space.sm },
  newVoices: { gap: space.xs },
  option: {
    flex: 1,
    padding: space.xs,
    borderRadius: radius.lg + space.xs,
    borderWidth: 2,
    borderColor: 'transparent',
  },
  optionOn: { borderColor: colors.ink },
  busy: { opacity: 0.5 },
});
