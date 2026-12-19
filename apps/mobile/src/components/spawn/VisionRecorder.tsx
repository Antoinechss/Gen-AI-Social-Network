import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, AppState, Linking, StyleSheet, View } from 'react-native';
import {
  RecordingPresets,
  requestRecordingPermissionsAsync,
  setAudioModeAsync,
  useAudioRecorder,
} from 'expo-audio';
import { File } from 'expo-file-system';

import { useHearVision } from '@/api/hooks/vision';
import { useAiConsent } from '@/auth/useAiConsent';
import { handleGatedError, useGate } from '@/auth/useGate';
import { Icon } from '@/components/icons/Icon';
import { Button, Tap, Text } from '@/components/ui';
import {
  clock,
  levelOf,
  MAX_RECORDING_MS,
  MIN_RECORDING_MS,
  usesLeftText,
  visionRefusalOf,
  type VisionResult,
} from '@/lib/spawn/vision';
import { colors, radius, space, touchTarget } from '@/theme';

const OPTIONS = { ...RecordingPresets.HIGH_QUALITY, isMeteringEnabled: true };
const TICK_MS = 100;
const BARS = 32;

const PROBLEMS = {
  denied:
    'Genials can’t use your microphone. You can allow it in Settings, or just write the fields below.',
  mic: 'The microphone didn’t start. Try again, or write the fields below.',
  short: 'A bit longer: at least 10 seconds.',
  nothing: 'We didn’t catch anything. Try again, or write the fields below.',
} as const;

const HINT = 'Their name, age, look, personality, voice, story and city.';

/** Gives the speaker back to videos once the microphone is done. */
const playbackOnly = () =>
  setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true }).catch(() => undefined);

function discard(uri: string | null) {
  if (!uri) return;
  try {
    new File(uri).delete();
  } catch {
    // It sits in the cache, which the system empties.
  }
}

type Phase = 'idle' | 'starting' | 'recording' | 'recorded' | 'listening';

/**
 * The big button above the form: record 10 to 30 seconds, then have the fields filled in.
 * Nothing leaves the phone before "Use it".
 */
export function VisionRecorder({
  onHeard,
  marked,
  onKeepAll,
  onNotSpawner,
}: {
  onHeard: (heard: VisionResult) => void;
  /** How many fields are still waiting to be kept or changed. */
  marked: number;
  onKeepAll: () => void;
  /** The server says this account can't spawn a genial (any more). */
  onNotSpawner?: () => void;
}) {
  const gate = useGate();
  const consent = useAiConsent();
  const recorder = useAudioRecorder(OPTIONS);
  const hear = useHearVision();
  const [phase, setPhase] = useState<Phase>('idle');
  const [problem, setProblem] = useState<string | null>(null);
  // What the server heard in the last note, and how many notes are left today.
  const [said, setSaid] = useState<{ transcript: string; usesLeft: number } | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [levels, setLevels] = useState<number[]>([]);
  const uri = useRef<string | null>(null);
  const startedAt = useRef(0);
  const live = useRef(false);
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      if (live.current) {
        live.current = false;
        void (async () => recorder.stop())().catch(() => undefined);
        void playbackOnly();
      }
      discard(uri.current);
    };
  }, [recorder]);

  const start = async () => {
    setProblem(null);
    setPhase('starting');
    discard(uri.current);
    uri.current = null;
    try {
      const permission = await requestRecordingPermissionsAsync();
      if (!alive.current) return;
      if (!permission.granted) {
        setPhase('idle');
        setProblem(PROBLEMS.denied);
        return;
      }
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
      await recorder.prepareToRecordAsync();
      if (!alive.current) {
        void playbackOnly();
        return;
      }
      recorder.record();
      live.current = true;
      startedAt.current = Date.now();
      setElapsed(0);
      setLevels([]);
      setPhase('recording');
    } catch {
      void playbackOnly();
      if (!alive.current) return;
      setPhase('idle');
      setProblem(PROBLEMS.mic);
    }
  };

  /** Ends the recording; false if there was none left to end. */
  const halt = useCallback(async () => {
    if (!live.current) return false;
    live.current = false;
    try {
      await recorder.stop();
      uri.current = recorder.uri;
    } catch {
      uri.current = null;
    }
    await playbackOnly();
    return true;
  }, [recorder]);

  const stop = useCallback(async () => {
    const length = Math.min(Date.now() - startedAt.current, MAX_RECORDING_MS);
    if (!(await halt()) || !alive.current) return;
    setElapsed(length);
    if (!uri.current || length < MIN_RECORDING_MS) {
      discard(uri.current);
      uri.current = null;
      setPhase('idle');
      setProblem(length < MIN_RECORDING_MS ? PROBLEMS.short : PROBLEMS.mic);
      return;
    }
    setPhase('recorded');
  }, [halt]);

  const redo = async () => {
    await halt();
    if (alive.current) await start();
  };

  // The clock and the meter. At 30 seconds, or when the app is left, the recording ends.
  useEffect(() => {
    if (phase !== 'recording') return;
    const timer = setInterval(() => {
      const length = Date.now() - startedAt.current;
      setElapsed(Math.min(length, MAX_RECORDING_MS));
      const level = levelOf(recorder.getStatus().metering);
      setLevels((current) => [...current.slice(1 - BARS), level]);
      if (length >= MAX_RECORDING_MS) void stop();
    }, TICK_MS);
    const app = AppState.addEventListener('change', (state) => {
      if (state === 'background') void stop();
    });
    return () => {
      clearInterval(timer);
      app.remove();
    };
  }, [phase, recorder, stop]);

  const send = () => {
    if (!uri.current) return;
    setProblem(null);
    setSaid(null);
    setPhase('listening');
    hear.mutate(
      { uri: uri.current },
      {
        onSuccess: ({ transcript, heard, usesLeft }) => {
          discard(uri.current);
          uri.current = null;
          setPhase('idle');
          setSaid({ transcript, usesLeft });
          if (Object.values(heard).every((value) => !value)) setProblem(PROBLEMS.nothing);
          else onHeard(heard);
        },
        onError: (error) => {
          const refusal = visionRefusalOf(error);
          // Signed out, muted or banned: said the same way as everywhere else.
          if (!refusal.message) handleGatedError('spawn')(error);
          if (refusal.drop) {
            discard(uri.current);
            uri.current = null;
          }
          setPhase(refusal.drop ? 'idle' : 'recorded');
          setProblem(refusal.message || null);
          if (refusal.notSpawner) onNotSpawner?.();
        },
      },
    );
  };

  const cancel = () => {
    discard(uri.current);
    uri.current = null;
    setProblem(null);
    setPhase('idle');
  };

  const problemText = problem ? (
    <Text accessibilityRole="alert" accessibilityLiveRegion="polite">
      {problem}
    </Text>
  ) : null;

  if (phase === 'idle' || phase === 'starting') {
    return (
      <View style={styles.block}>
        <Tap
          accessibilityRole="button"
          accessibilityLabel="Express your vision"
          accessibilityHint="Records 10 to 30 seconds, then fills in the fields below"
          disabled={phase === 'starting'}
          onPress={() => gate('spawn', () => consent(() => void start()))}
          style={styles.hero}
        >
          <Icon name="mic" size={36} color={colors.text.onInk} />
          <Text variant="title" tone="onInk">
            Express your vision
          </Text>
          <Text variant="small" tone="onInk">
            {phase === 'starting'
              ? 'Starting the microphone…'
              : 'Say it out loud, 10 to 30 seconds'}
          </Text>
        </Tap>
        {problemText}
        {said && usesLeftText(said.usesLeft) ? (
          <Text variant="small" tone="secondary">
            {usesLeftText(said.usesLeft)}
          </Text>
        ) : null}
        {said?.transcript ? (
          <View style={styles.said}>
            <Text variant="small" tone="secondary">
              We heard
            </Text>
            <Text>“{said.transcript}”</Text>
          </View>
        ) : null}
        {problem === PROBLEMS.denied ? (
          <Button
            title="Open Settings"
            variant="secondary"
            onPress={() => void Linking.openSettings()}
          />
        ) : null}
        {marked > 0 ? (
          <View style={styles.marked} accessibilityLiveRegion="polite">
            <Text style={styles.markedText}>
              {marked === 1 ? '1 field' : `${marked} fields`} filled in below. Keep or change each
              one.
            </Text>
            <Button title="Keep all" variant="secondary" onPress={onKeepAll} />
          </View>
        ) : null}
      </View>
    );
  }

  return (
    <View style={styles.card}>
      {phase === 'recording' ? (
        <>
          <Text variant="heading" accessibilityLiveRegion="polite">
            Recording
          </Text>
          <Text
            variant="title"
            accessibilityLabel={`${clock(elapsed)} of ${clock(MAX_RECORDING_MS)}`}
          >
            {clock(elapsed)} / {clock(MAX_RECORDING_MS)}
          </Text>
          <Waveform levels={levels} />
          <Text variant="label">
            {elapsed < MIN_RECORDING_MS ? 'At least 10 seconds' : 'Stop when you’re done'}
          </Text>
          <Text variant="small" tone="secondary" style={styles.centered}>
            {HINT}
          </Text>
          <View style={styles.row}>
            <Button
              title="Redo"
              variant="secondary"
              style={styles.grow}
              onPress={() => void redo()}
            />
            <Button title="Stop" style={styles.grow} onPress={() => void stop()} />
          </View>
        </>
      ) : null}
      {phase === 'recorded' ? (
        <>
          <Text variant="heading">Your recording: {clock(elapsed)}</Text>
          {problemText}
          <View style={styles.row}>
            <Button
              title="Redo"
              variant="secondary"
              style={styles.grow}
              onPress={() => void redo()}
            />
            <Button title="Use it" style={styles.grow} onPress={send} />
          </View>
          <Tap accessibilityRole="button" onPress={cancel} style={styles.cancel}>
            <Text variant="label" tone="secondary">
              Cancel
            </Text>
          </Tap>
        </>
      ) : null}
      {phase === 'listening' ? (
        <View style={styles.listening} accessibilityLiveRegion="polite">
          <ActivityIndicator color={colors.text.primary} />
          <Text variant="heading">Listening…</Text>
        </View>
      ) : null}
    </View>
  );
}

/** The last few seconds of the microphone, newest on the right. */
function Waveform({ levels }: { levels: number[] }) {
  const bars = [...Array<number>(Math.max(0, BARS - levels.length)).fill(0), ...levels];
  return (
    <View style={styles.wave} testID="waveform" accessible={false}>
      {bars.map((level, i) => (
        <View key={i} style={[styles.bar, { height: 4 + level * 40 }]} />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  block: { gap: space.sm },
  hero: {
    minHeight: 132,
    alignItems: 'center',
    justifyContent: 'center',
    gap: space.sm,
    padding: space.lg,
    borderRadius: radius.lg,
    backgroundColor: colors.ink,
  },
  card: {
    minHeight: 132,
    alignItems: 'center',
    justifyContent: 'center',
    gap: space.md,
    padding: space.lg,
    borderRadius: radius.lg,
    backgroundColor: colors.bg.surface,
  },
  wave: { height: 44, flexDirection: 'row', alignItems: 'center', gap: 3 },
  bar: { width: 4, borderRadius: 2, backgroundColor: colors.ink },
  row: { alignSelf: 'stretch', flexDirection: 'row', gap: space.sm },
  grow: { flex: 1 },
  cancel: { minHeight: touchTarget, justifyContent: 'center', paddingHorizontal: space.lg },
  listening: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  said: {
    gap: space.xs,
    padding: space.md,
    borderRadius: radius.md,
    backgroundColor: colors.bg.surface,
  },
  marked: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  markedText: { flex: 1 },
  centered: { textAlign: 'center' },
});
