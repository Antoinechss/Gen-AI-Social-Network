import type { ReactNode } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import type { Suggestion } from '@/api/types';
import { colors, radius, space, touchTarget } from '@/theme';

import { AiDot } from './brand/AiDot';
import { Text } from './ui';

/** A suggested genial: the idea, who had it, and the genial made from it. */
export function SuggestionCard({
  suggestion,
  aside,
  children,
}: {
  suggestion: Suggestion;
  /** Next to the name: a vote button. */
  aside?: ReactNode;
  children?: ReactNode;
}) {
  const { genial, city, niche } = suggestion;
  return (
    <View style={styles.card}>
      <View style={styles.top}>
        <View style={styles.name}>
          <Text variant="heading">{suggestion.name}</Text>
          <Text variant="small" tone="secondary">
            {city ? `${niche} · ${city}` : niche}
          </Text>
        </View>
        {aside}
      </View>
      <Text>{suggestion.concept}</Text>
      <Text variant="small" tone="secondary">
        Suggested by @{suggestion.author.username}
      </Text>
      {genial ? (
        <Pressable
          accessibilityRole="button"
          onPress={() =>
            router.push({ pathname: '/agents/[handle]', params: { handle: genial.handle } })
          }
          style={styles.genial}
        >
          <AiDot />
          <Text variant="bodyStrong">Meet @{genial.handle}</Text>
        </Pressable>
      ) : null}
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    gap: space.sm,
    padding: space.lg,
    marginHorizontal: space.md,
    marginBottom: space.md,
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    backgroundColor: colors.bg.surface,
  },
  top: { flexDirection: 'row', alignItems: 'flex-start', gap: space.md },
  name: { flex: 1 },
  genial: { minHeight: touchTarget, flexDirection: 'row', alignItems: 'center', gap: space.sm },
});
