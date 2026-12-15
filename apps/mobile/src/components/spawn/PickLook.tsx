import { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, View } from 'react-native';

import type { Spawn } from '@/api/types';
import { Button, Text } from '@/components/ui';
import { colors, radius, space } from '@/theme';

import { LookImage } from './LookImage';
import { LookViewer } from './LookViewer';
import { VoiceOption } from './VoiceOption';

/**
 * Three looks and three voices: pick one of each, or ask for new looks (the voices stay),
 * up to `tries_max` sets in all. `error` is what the last call said, if it failed.
 */
export function PickLook({
  spawn,
  busy,
  error,
  onTryAgain,
  onConfirm,
}: {
  spawn: Spawn;
  /** A call is in flight: nothing can be changed. */
  busy: boolean;
  error: string | null;
  onTryAgain: () => void;
  onConfirm: (pick: { look_id: string; voice_id: string }) => void;
}) {
  const [look, setLook] = useState<string | null>(null);
  const [voice, setVoice] = useState<string | null>(null);
  const [playing, setPlaying] = useState<string | null>(null);
  // The look open full screen, by position.
  const [viewing, setViewing] = useState<number | null>(null);
  // New looks have new ids: a pick of an old one no longer counts.
  const lookId = spawn.looks.some((l) => l.id === look) ? look : null;
  const voiceId = spawn.voices.some((v) => v.id === voice) ? voice : null;
  const left = spawn.tries_max - spawn.tries_used;
  const expires = spawn.expires_at ? new Date(spawn.expires_at) : null;

  return (
    <ScrollView contentContainerStyle={styles.container}>
      <View style={styles.column}>
        <Text variant="title" accessibilityRole="header">
          Pick {spawn.name}’s look and voice
        </Text>
        <Text tone="secondary">Tap a look to see it full screen, then choose the voice.</Text>
        <View style={styles.row}>
          {spawn.looks.map((candidate, i) => {
            const on = candidate.id === lookId;
            return (
              <Pressable
                key={candidate.id}
                accessibilityRole="button"
                accessibilityLabel={`Look ${i + 1}`}
                accessibilityHint="Opens it full screen"
                accessibilityState={{ selected: on, disabled: busy }}
                disabled={busy}
                onPress={() => setViewing(i)}
                style={[styles.option, on && styles.optionOn, busy && styles.busy]}
              >
                <LookImage uri={candidate.image_url} label={`Look ${i + 1}`} />
              </Pressable>
            );
          })}
        </View>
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
        {error ? (
          <Text variant="small" accessibilityLiveRegion="polite">
            {error}
          </Text>
        ) : null}
        <Button
          title={busy ? 'One moment…' : 'Use this look and voice'}
          disabled={lookId === null || voiceId === null || busy}
          onPress={() => {
            if (lookId && voiceId) onConfirm({ look_id: lookId, voice_id: voiceId });
          }}
        />
        <Button
          title="Try new looks"
          variant="secondary"
          disabled={left <= 0 || busy}
          onPress={onTryAgain}
        />
        <Text variant="small" tone="secondary" accessibilityLiveRegion="polite">
          {left > 0
            ? `${left} ${left === 1 ? 'try' : 'tries'} left. The voices stay the same.`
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
