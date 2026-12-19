import { useEffect, useRef, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Switch, View } from 'react-native';

import { useVisionEnabled } from '@/api/hooks/config';
import { useGate } from '@/auth/useGate';
import { Icon } from '@/components/icons/Icon';
import { Button, Tap, Text, TextField } from '@/components/ui';
import {
  CONFIRMATION,
  GENDERS,
  LIMITS,
  ageProblem,
  firstProblem,
  type SpawnDraft,
} from '@/lib/spawn/draft';
import { euro, SPAWN_TICKET } from '@/lib/plans';
import { saveDraft } from '@/lib/spawn/draftStore';
import { pickExamples } from '@/lib/spawn/examples';
import { loadCities, searchCities } from '@/lib/spawn/cities';
import { applyVision, type VisionField, type VisionResult } from '@/lib/spawn/vision';
import { colors, radius, space, touchTarget } from '@/theme';
import { FORM_KEYBOARD } from '@/lib/keyboard';

import { Checkbox, Field } from './Field';
import { VisionRecorder } from './VisionRecorder';

export const SAVE_DELAY_MS = 400;

const GENDER_LABELS = {
  woman: 'Woman',
  man: 'Man',
} as const;

/** Screen 1: everything about the new genial, all of it required. */
export function SpawnForm({
  initial,
  onSubmit,
  submitting = false,
  error = null,
  canRetry = false,
  onNotSpawner,
}: {
  initial: SpawnDraft;
  onSubmit: (draft: SpawnDraft) => void;
  /** The form was sent and nothing has answered yet. */
  submitting?: boolean;
  /** Why the last send was refused or failed. */
  error?: string | null;
  /** The same form can be sent again as it is (no answer came, or our server failed). */
  canRetry?: boolean;
  /** A voice note was refused because this account can't spawn a genial. */
  onNotSpawner?: () => void;
}) {
  const [draft, setDraft] = useState<SpawnDraft>(initial);
  const gate = useGate();
  const visionOn = useVisionEnabled();
  // Keep what was typed on the phone, a moment after the typing stops.
  useEffect(() => {
    const timer = setTimeout(() => void saveDraft(draft).catch(() => undefined), SAVE_DELAY_MS);
    return () => clearTimeout(timer);
  }, [draft]);
  // What the marked fields held before the voice filled them; gone if the screen is left.
  const [before, setBefore] = useState<Partial<SpawnDraft>>({});
  const without = (current: SpawnDraft, key: keyof SpawnDraft) =>
    current.unreviewed?.filter((field) => field !== key);
  // Writing in a field is reviewing it.
  const set = <K extends keyof SpawnDraft>(key: K, value: SpawnDraft[K]) =>
    setDraft((current) => ({ ...current, [key]: value, unreviewed: without(current, key) }));
  // Listening takes a while: what is heard goes onto the form as it is when the answer comes,
  // not as it was when the recording was sent.
  const latest = useRef(draft);
  useEffect(() => {
    latest.current = draft;
  }, [draft]);
  const heard = (result: VisionResult) => {
    const { draft: filled, previous } = applyVision(latest.current, result);
    setDraft(filled);
    setBefore((current) => ({ ...current, ...previous }));
  };
  const keep = (key: VisionField) =>
    setDraft((current) => ({ ...current, unreviewed: without(current, key) }));
  /** The highlight of a field the voice filled, with what can be done about it. */
  const fresh = (key: VisionField) => {
    if (!draft.unreviewed?.includes(key)) return undefined;
    const old = before[key];
    return {
      onKeep: () => keep(key),
      onUndo: old === undefined ? undefined : () => set(key, old),
    };
  };
  const problem = firstProblem(draft);
  // Said under the field once something is typed; not said again under the button.
  const ageHint = draft.age.trim() === '' ? null : ageProblem(draft);

  // Chosen once per visit: placeholders only, never typed into a field.
  const [examples] = useState(() => pickExamples());

  return (
    <ScrollView contentContainerStyle={styles.container} {...FORM_KEYBOARD}>
      <View style={styles.column}>
        <Text variant="title" accessibilityRole="header">
          Unleash your creative self
        </Text>

        {visionOn ? (
          <VisionRecorder
            onHeard={heard}
            marked={draft.unreviewed?.length ?? 0}
            onKeepAll={() => setDraft((current) => ({ ...current, unreviewed: [] }))}
            onNotSpawner={onNotSpawner}
          />
        ) : null}

        <Field
          label="Name"
          fresh={fresh('name')}
          counter={`${draft.name.length}/${LIMITS.nameMax}`}
        >
          <TextField
            value={draft.name}
            onChangeText={(value) => set('name', value)}
            accessibilityLabel="Name"
            placeholder={examples.name}
            maxLength={LIMITS.nameMax}
            autoCorrect={false}
          />
        </Field>

        <Field label="Age" fresh={fresh('age')} hint={ageHint ?? undefined}>
          <TextField
            value={draft.age}
            onChangeText={(value) => set('age', value.replace(/[^0-9]/g, ''))}
            accessibilityLabel="Age"
            placeholder={examples.age}
            keyboardType="number-pad"
            maxLength={2}
          />
        </Field>

        <Field label="Gender" fresh={fresh('gender')}>
          <View style={styles.genders} accessibilityRole="radiogroup">
            {GENDERS.map((gender) => (
              <Button
                key={gender}
                title={GENDER_LABELS[gender]}
                variant={draft.gender === gender ? 'primary' : 'secondary'}
                accessibilityRole="radio"
                accessibilityState={{ selected: draft.gender === gender }}
                onPress={() => set('gender', gender)}
              />
            ))}
          </View>
        </Field>

        <Field
          label="Look"
          fresh={fresh('look')}
          counter={`${draft.look.length}/${LIMITS.textMax}`}
        >
          <TextField
            style={styles.paragraph}
            value={draft.look}
            onChangeText={(value) => set('look', value)}
            accessibilityLabel="Look"
            placeholder={examples.look}
            maxLength={LIMITS.textMax}
            multiline
          />
        </Field>

        <Field
          label="Personality"
          fresh={fresh('personality')}
          counter={`${draft.personality.length}/${LIMITS.personalityMax}`}
        >
          <TextField
            style={styles.paragraph}
            value={draft.personality}
            onChangeText={(value) => set('personality', value)}
            accessibilityLabel="Personality"
            placeholder={examples.personality}
            maxLength={LIMITS.personalityMax}
            multiline
          />
        </Field>

        <Field label="Voice" fresh={fresh('voice')}>
          <TextField
            value={draft.voice}
            onChangeText={(value) => set('voice', value)}
            accessibilityLabel="Voice"
            placeholder={examples.voice}
            maxLength={LIMITS.voiceMax}
          />
        </Field>

        <Field
          label="Story start"
          fresh={fresh('story')}
          counter={`${draft.story.length}/${LIMITS.textMax}`}
        >
          <TextField
            style={styles.paragraph}
            value={draft.story}
            onChangeText={(value) => set('story', value)}
            accessibilityLabel="Story start"
            placeholder={examples.story}
            maxLength={LIMITS.textMax}
            multiline
          />
        </Field>

        <Field label="Home city" fresh={fresh('city')}>
          <CityPicker value={draft.city} onChange={(city) => set('city', city)} />
        </Field>

        <View style={styles.credit}>
          <Text style={styles.creditText}>Show my name on the genial</Text>
          <Switch
            accessibilityLabel="Show my name on the genial"
            value={draft.showCredit}
            onValueChange={(value) => set('showCredit', value)}
          />
        </View>

        <Checkbox
          label={CONFIRMATION}
          checked={draft.confirmed}
          onChange={(value) => set('confirmed', value)}
        />

        {problem && problem !== ageHint ? (
          <Text variant="small" tone="secondary" accessibilityLiveRegion="polite">
            {problem}
          </Text>
        ) : null}
        <View style={styles.ticket}>
          <Text variant="bodyStrong">Spawn ticket: {euro(SPAWN_TICKET.cents)}</Text>
          {SPAWN_TICKET.includes.map((line) => (
            <Text key={line} variant="small" tone="secondary">
              {line}
            </Text>
          ))}
        </View>
        {error ? (
          <Text accessibilityLiveRegion="polite" accessibilityRole="alert">
            {error}
          </Text>
        ) : null}
        {error && canRetry ? (
          <Button
            title="Retry"
            variant="secondary"
            disabled={submitting || problem !== null}
            onPress={() => gate('spawn', () => onSubmit(draft))}
          />
        ) : null}
        <Button
          title={submitting ? 'Sending…' : 'Create my genial'}
          disabled={problem !== null || submitting}
          onPress={() => gate('spawn', () => onSubmit(draft))}
        />
      </View>
    </ScrollView>
  );
}

/** A search field over every city above 50,000 people; picking one replaces the field. */
function CityPicker({
  value,
  onChange,
}: {
  value: string | null;
  onChange: (city: string | null) => void;
}) {
  const [query, setQuery] = useState('');
  // Read the list as the form opens, so the first letter typed doesn't wait for it.
  useEffect(() => void loadCities(), []);
  const matches = searchCities(query);

  if (value) {
    return (
      <View style={styles.picked}>
        <Icon name="map-pin" size={18} color={colors.text.primary} />
        <Text variant="bodyStrong" style={styles.pickedText}>
          {value}
        </Text>
        <Tap
          accessibilityRole="button"
          accessibilityLabel="Change home city"
          onPress={() => {
            onChange(null);
            setQuery('');
          }}
          style={styles.change}
        >
          <Text variant="label">Change</Text>
        </Tap>
      </View>
    );
  }
  return (
    <View style={styles.cities}>
      <TextField
        value={query}
        onChangeText={setQuery}
        placeholder="Search a city"
        accessibilityLabel="Home city"
        autoCorrect={false}
      />
      {matches.map((city) => (
        <Pressable
          key={city}
          accessibilityRole="button"
          accessibilityLabel={city}
          onPress={() => onChange(city)}
          style={({ pressed }) => [styles.city, pressed && styles.pressed]}
        >
          <Icon name="map-pin" size={16} color={colors.text.secondary} />
          <Text>{city}</Text>
        </Pressable>
      ))}
      {matches.length > 0 ? (
        <Text variant="small" tone="secondary">
          City data from GeoNames (CC BY 4.0).
        </Text>
      ) : null}
      {query.trim() !== '' && matches.length === 0 ? (
        <Text variant="small" tone="secondary">
          No city found. Try another name.
        </Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { padding: space.lg, paddingBottom: space.xxl },
  column: { width: '100%', maxWidth: 560, alignSelf: 'center', gap: space.xl },
  credit: { minHeight: touchTarget, flexDirection: 'row', alignItems: 'center', gap: space.md },
  creditText: { flex: 1 },
  ticket: { gap: space.xs },
  genders: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  paragraph: { minHeight: 110, textAlignVertical: 'top' },
  cities: { gap: space.xs },
  city: {
    minHeight: touchTarget,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    paddingHorizontal: space.sm,
  },
  picked: {
    minHeight: touchTarget,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    paddingHorizontal: space.md,
    borderRadius: radius.md,
    backgroundColor: colors.chip.bg,
  },
  pickedText: { flex: 1 },
  change: { minHeight: touchTarget, justifyContent: 'center', paddingHorizontal: space.sm },
  pressed: { opacity: 0.6 },
});
