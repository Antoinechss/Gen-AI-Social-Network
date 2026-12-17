import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import type { Spawn } from '@/api/types';
import { AiDot } from '@/components/brand/AiDot';
import { Button, Tap, Text } from '@/components/ui';
import { haptic } from '@/lib/haptics';
import { colors, radius, space, touchTarget } from '@/theme';

import { ClipPlayer } from './ClipPlayer';
import { FramedLook } from './FramedLook';
import { Stage } from './Stage';

/**
 * A `clip` spawn's voice (ADR 0051): the genial speaks, and the person keeps that voice or
 * asks for another, `new_voices_left` times. Earlier clips stay, to hear again and keep. A
 * clip with too little speech in it can't be kept, and says so.
 */
export function ClipScreen({
  spawn,
  lookUri,
  busy,
  error,
  unchanged,
  onKeep,
  onNewVoice,
  onReload,
}: {
  spawn: Spawn;
  lookUri: string | null;
  /** A call is in flight: nothing can be changed. */
  busy: boolean;
  error: string | null;
  /** A new voice was asked for and the spawn came back with the clips it had. */
  unchanged: boolean;
  onKeep: (voiceId: string) => void;
  onNewVoice: () => void;
  onReload: () => Promise<unknown>;
}) {
  const [picked, setPicked] = useState<string | null>(null);
  // The newest is the one to hear first.
  const voice = spawn.voices.find((v) => v.id === picked) ?? spawn.voices.at(-1);
  const keepable = voice !== undefined && voice.keepable !== false;
  const left = spawn.new_voices_left;
  const anotherKeepable = spawn.voices.some((v) => v.id !== voice?.id && v.keepable !== false);
  const expires = spawn.expires_at ? new Date(spawn.expires_at) : null;

  return (
    <Stage
      media={
        voice?.video_url ? (
          <ClipPlayer
            key={voice.id}
            url={voice.video_url}
            poster={lookUri}
            name={spawn.name}
            onReload={onReload}
          />
        ) : lookUri ? (
          <FramedLook uri={lookUri} name={spawn.name} />
        ) : null
      }
    >
      <View style={styles.name}>
        <Text variant="title" tone="onMedia" accessibilityRole="header">
          {spawn.name}
        </Text>
        <AiDot />
      </View>
      <View accessibilityLiveRegion="polite" style={styles.messages}>
        {voice && !keepable ? (
          <Text tone="onMedia">
            This clip can’t be kept: there isn’t enough speech in it.
            {anotherKeepable ? ' You can keep another one.' : ''}
          </Text>
        ) : null}
        {unchanged ? (
          <Text tone="onMedia">
            We couldn’t make a new voice this time. Your earlier clips are still here.
          </Text>
        ) : null}
        {error ? <Text tone="onMedia">{error}</Text> : null}
      </View>
      {spawn.voices.length > 1 ? (
        <View style={styles.clips} accessibilityRole="radiogroup">
          {spawn.voices.map((candidate, i) => {
            const on = candidate.id === voice?.id;
            return (
              <Tap
                key={candidate.id}
                accessibilityRole="radio"
                accessibilityLabel={
                  candidate.keepable === false ? `Clip ${i + 1}, can’t be kept` : `Clip ${i + 1}`
                }
                accessibilityState={{ selected: on, disabled: busy }}
                disabled={busy}
                onPress={() => {
                  haptic.select();
                  setPicked(candidate.id);
                }}
                style={[styles.clip, on && styles.clipOn]}
              >
                <Text variant="bodyStrong" tone={on ? 'primary' : 'onMedia'}>
                  Clip {i + 1}
                </Text>
              </Tap>
            );
          })}
        </View>
      ) : null}
      {keepable ? (
        <Button
          title={busy ? 'One moment…' : 'Keep this voice'}
          variant="secondary"
          disabled={busy}
          onPress={() => {
            haptic.success();
            onKeep(voice.id);
          }}
        />
      ) : null}
      {left > 0 ? (
        <Tap
          accessibilityRole="button"
          accessibilityState={{ disabled: busy }}
          disabled={busy}
          onPress={onNewVoice}
          style={[styles.another, busy && styles.busy]}
        >
          <Text variant="bodyStrong" tone="onMedia">
            New voice ({left} {left === 1 ? 'try' : 'tries'} left)
          </Text>
        </Tap>
      ) : (
        <Text variant="small" tone="onMediaMuted" style={styles.centered}>
          No new voices left.
        </Text>
      )}
      {expires ? (
        <Text variant="small" tone="onMediaMuted" style={styles.centered}>
          Choose by {expires.toLocaleDateString()} {expires.toLocaleTimeString()}, or the spawn
          expires.
        </Text>
      ) : null}
    </Stage>
  );
}

const styles = StyleSheet.create({
  name: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  messages: { gap: space.xs },
  clips: { flexDirection: 'row', gap: space.sm },
  clip: {
    flex: 1,
    minHeight: touchTarget,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.mediaChip.border,
  },
  clipOn: { backgroundColor: colors.bg.surface, borderColor: colors.bg.surface },
  another: {
    minHeight: touchTarget,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.mediaChip.border,
    backgroundColor: colors.mediaChip.bg,
  },
  busy: { opacity: 0.5 },
  centered: { textAlign: 'center' },
});
