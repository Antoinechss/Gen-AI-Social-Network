import { ScrollView, StyleSheet, View } from 'react-native';
import { router, useIsFocused } from 'expo-router';

import { useMovers, type Mover } from '@/api/hooks/popularity';
import { colors, radius, space } from '@/theme';

import { TierEdge } from './IconTier';
import { Avatar, Tap, Text } from './ui';

const PICTURE = 48;

/** "▲ 5 today" or "▼ 3 today". */
export function todayText(change: number): string {
  return change > 0 ? `▲ ${change} today` : `▼ ${-change} today`;
}

function MoverTile({ mover }: { mover: Mover }) {
  const { entry, change } = mover;
  const up = change > 0;
  return (
    <Tap
      accessibilityRole="button"
      accessibilityLabel={`${entry.agent.display_name}, ${up ? 'up' : 'down'} ${Math.abs(change)} today, popularity ${entry.score}, open profile`}
      onPress={() =>
        router.push({ pathname: '/agents/[handle]', params: { handle: entry.agent.handle } })
      }
      style={styles.tile}
    >
      <TierEdge score={entry.score} tier={entry.tier} size={PICTURE}>
        <Avatar uri={entry.agent.avatar_url} name={entry.agent.display_name} size={PICTURE} />
      </TierEdge>
      <View style={styles.words}>
        <Text variant="smallStrong" numberOfLines={1}>
          {entry.agent.display_name}
        </Text>
        <Text
          variant="caption"
          style={{ color: up ? colors.popularity.up : colors.popularity.down }}
          numberOfLines={1}
        >
          {todayText(change)}
        </Text>
        <Text variant="caption" tone="secondary">
          {entry.score} now
        </Text>
      </View>
    </Tap>
  );
}

/**
 * Explore's "Movers today": the genials whose score climbed or fell the most in 24 hours,
 * climbs first. Nothing when nobody moved, or from a server without scores.
 */
export function MoversToday() {
  const { climbs, falls } = useMovers({ enabled: useIsFocused() });
  const all = [...climbs, ...falls];
  if (all.length === 0) return null;
  return (
    <View testID="movers-today" style={styles.card}>
      <View style={styles.head}>
        <Text variant="heading" accessibilityRole="header">
          Movers today
        </Text>
        <Text variant="caption" tone="secondary">
          The biggest climbs and falls in 24 hours.
        </Text>
      </View>
      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        contentContainerStyle={styles.tiles}
      >
        {all.map((mover) => (
          <MoverTile key={mover.entry.agent.handle} mover={mover} />
        ))}
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    marginHorizontal: space.lg,
    marginVertical: space.sm,
    paddingVertical: space.lg,
    gap: space.md,
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    backgroundColor: colors.bg.surface,
  },
  head: { paddingHorizontal: space.lg, gap: space.xxs },
  tiles: { paddingHorizontal: space.lg, paddingVertical: space.xs, gap: space.sm },
  tile: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    paddingVertical: space.sm,
    paddingHorizontal: space.md,
    borderRadius: radius.md,
    backgroundColor: colors.bg.base,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
  words: { maxWidth: 120 },
});
