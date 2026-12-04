import { useState } from 'react';
import { Alert, ScrollView, StyleSheet, Switch, View } from 'react-native';
import { router } from 'expo-router';

import { ApiError, errorMessage, isRestricted, isSignInRequired } from '@/api/errors';
import { useCreateSuggestion } from '@/api/hooks/suggestions';
import { handleGatedError } from '@/auth/useGate';
import { Button, Text, TextField } from '@/components/ui';
import { colors, space, touchTarget } from '@/theme';

export const RULES =
  'Genials are fictional adults. No real person, no real brand, nobody under 18. Every idea is checked before others see it. We may use it freely and without payment; it gives you no ownership, and the genial made from it may differ, or never be made.';

const CONCEPT_MIN = 20;

/** The form for a new genial. */
export default function NewSuggestionScreen() {
  const create = useCreateSuggestion();
  const [name, setName] = useState('');
  const [concept, setConcept] = useState('');
  const [niche, setNiche] = useState('');
  const [city, setCity] = useState('');
  const [credit, setCredit] = useState(true);
  const ready = name.trim() !== '' && niche.trim() !== '' && concept.trim().length >= CONCEPT_MIN;

  const submit = () =>
    create.mutate(
      {
        name: name.trim(),
        concept: concept.trim(),
        niche: niche.trim(),
        city: city.trim() || null,
        show_credit: credit,
      },
      {
        onSuccess: (made) => {
          router.back();
          Alert.alert(
            'Thanks',
            made.status === 'listed'
              ? 'Your idea is up for votes.'
              : 'We’ll check your idea first. Follow it under My account, My suggestions.',
          );
        },
        onError: (error) => {
          if (isSignInRequired(error) || isRestricted(error)) handleGatedError('suggest')(error);
        },
      },
    );

  return (
    <ScrollView contentContainerStyle={styles.container} keyboardShouldPersistTaps="handled">
      <TextField
        value={name}
        onChangeText={setName}
        placeholder="Name"
        accessibilityLabel="Name"
        maxLength={50}
      />
      <TextField
        style={styles.concept}
        value={concept}
        onChangeText={setConcept}
        placeholder="Who are they, and what would they post?"
        accessibilityLabel="Concept"
        maxLength={500}
        multiline
      />
      <Text variant="caption" tone="secondary">
        {concept.length}/500, at least {CONCEPT_MIN}
      </Text>
      <TextField
        value={niche}
        onChangeText={setNiche}
        placeholder="Niche, for example slow coastal life"
        accessibilityLabel="Niche"
        maxLength={60}
      />
      <TextField
        value={city}
        onChangeText={setCity}
        placeholder="Home city (optional)"
        accessibilityLabel="Home city"
        maxLength={100}
      />
      <View style={styles.credit}>
        <Text style={styles.creditText}>Show my name on the genial</Text>
        <Switch
          accessibilityLabel="Show my name on the genial"
          value={credit}
          onValueChange={setCredit}
        />
      </View>
      <Text variant="small" tone="secondary">
        {RULES}
      </Text>
      {create.isError ? (
        <Text accessibilityRole="alert" tone="danger">
          {why(create.error)}
        </Text>
      ) : null}
      <Button title="Send my idea" onPress={submit} disabled={!ready || create.isPending} />
    </ScrollView>
  );
}

function why(error: unknown): string {
  if (error instanceof ApiError && error.status === 429) {
    return 'That’s enough ideas for today. Come back tomorrow.';
  }
  if (error instanceof ApiError && error.code === 'suggestion_blocked') return error.message;
  return errorMessage(error);
}

const styles = StyleSheet.create({
  container: { padding: space.lg, gap: space.md },
  concept: { minHeight: 120, textAlignVertical: 'top' },
  credit: { minHeight: touchTarget, flexDirection: 'row', alignItems: 'center', gap: space.md },
  creditText: { flex: 1, color: colors.text.primary },
});
