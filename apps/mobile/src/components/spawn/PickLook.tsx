import { Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { Button, Text } from '@/components/ui';
import { MAX_TRIES, type LookCandidate } from '@/lib/spawn/mock';
import { colors, radius, space } from '@/theme';

import { LookImage } from './LookImage';

/** Screen 3: three candidate looks; pick one, or try again up to MAX_TRIES times in all. */
export function PickLook({
  name,
  candidates,
  selected,
  onSelect,
  tries,
  busy,
  onTryAgain,
  onConfirm,
}: {
  name: string;
  candidates: LookCandidate[];
  selected: string | null;
  onSelect: (id: string) => void;
  tries: number;
  busy: boolean;
  onTryAgain: () => void;
  onConfirm: () => void;
}) {
  const left = MAX_TRIES - tries;
  return (
    <ScrollView contentContainerStyle={styles.container}>
      <View style={styles.column}>
        <Text variant="title" accessibilityRole="header">
          Pick {name}’s look
        </Text>
        <Text tone="secondary">Choose the one that feels right.</Text>
        <View style={styles.row}>
          {candidates.map((look) => {
            const on = look.id === selected;
            return (
              <Pressable
                key={look.id}
                accessibilityRole="button"
                accessibilityLabel={look.label}
                accessibilityState={{ selected: on, disabled: busy }}
                disabled={busy}
                onPress={() => onSelect(look.id)}
                style={[styles.option, on && styles.optionOn, busy && styles.busy]}
              >
                <LookImage look={look} />
              </Pressable>
            );
          })}
        </View>
        <Button title="Use this look" disabled={selected === null || busy} onPress={onConfirm} />
        <Button
          title={busy ? 'Trying again…' : 'Try again'}
          variant="secondary"
          disabled={left <= 0 || busy}
          onPress={onTryAgain}
        />
        <Text variant="small" tone="secondary" accessibilityLiveRegion="polite">
          {left > 0
            ? `${left} ${left === 1 ? 'try' : 'tries'} left.`
            : 'No tries left. Pick one of these.'}
        </Text>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { padding: space.lg, paddingBottom: space.xxl },
  column: { width: '100%', maxWidth: 560, alignSelf: 'center', gap: space.lg },
  row: { flexDirection: 'row', gap: space.sm },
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
