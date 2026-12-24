import { FlatList, StyleSheet } from 'react-native';

import type { LeaderboardCity } from '@/api/types';
import { colors, space, touchTarget } from '@/theme';

import { Tap, Text } from './ui';

/** One city: its name and country together (two cities can share a name). */
export const cityKey = (place: Pick<LeaderboardCity, 'city' | 'country'>) =>
  `${place.city}|${place.country}`;

/** "Paris", or "Paris, US" when another city of the list has the same name. */
export function cityName(place: LeaderboardCity, all: readonly LeaderboardCity[]): string {
  const twin = all.some((other) => other.city === place.city && other.country !== place.country);
  return twin ? `${place.city}, ${place.country}` : place.city;
}

/**
 * The home cities that have genials, the most genials first, as a row of pills to pick one.
 * The chosen one is filled in.
 */
export function CityPicker({
  cities,
  value,
  onChange,
}: {
  cities: readonly LeaderboardCity[];
  value: string | null;
  onChange: (place: LeaderboardCity) => void;
}) {
  return (
    <FlatList
      testID="city-picker"
      horizontal
      showsHorizontalScrollIndicator={false}
      data={cities}
      keyExtractor={cityKey}
      contentContainerStyle={styles.row}
      accessibilityRole="tablist"
      renderItem={({ item }) => {
        const chosen = cityKey(item) === value;
        const name = cityName(item, cities);
        return (
          <Tap
            accessibilityRole="tab"
            accessibilityState={{ selected: chosen }}
            accessibilityLabel={`${item.city}, ${item.country_name}, ${item.genials_count} ${
              item.genials_count === 1 ? 'genial' : 'genials'
            }`}
            onPress={() => onChange(item)}
            style={[styles.pill, chosen && styles.chosen]}
          >
            <Text variant="smallStrong" tone={chosen ? 'onInk' : 'primary'}>
              {name}
            </Text>
            <Text variant="caption" tone={chosen ? 'onInk' : 'secondary'}>
              {item.genials_count}
            </Text>
          </Tap>
        );
      }}
    />
  );
}

const styles = StyleSheet.create({
  row: { paddingHorizontal: space.lg, gap: space.sm },
  pill: {
    minHeight: touchTarget,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.xs,
    paddingHorizontal: space.md,
    borderRadius: touchTarget / 2,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    backgroundColor: colors.bg.surface,
  },
  chosen: { backgroundColor: colors.ink, borderColor: colors.ink },
});
