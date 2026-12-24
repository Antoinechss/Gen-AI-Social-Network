import { StyleSheet, View } from 'react-native';
import { router } from 'expo-router';
import { LinearGradient } from 'expo-linear-gradient';

import { useLeaderboard } from '@/api/hooks/popularity';
import { flattenPages } from '@/api/pagination';
import type { LeaderboardEntry } from '@/api/types';
import { isIcon } from '@/lib/tiers';
import { colors, radius, space, textGradient } from '@/theme';

import { Icon } from './icons/Icon';
import { IconBadge, TierEdge } from './IconTier';
import { ScoreChange, ScoreChip } from './Popularity';
import { Avatar, Tap, Text } from './ui';

const openProfile = (handle: string) =>
  router.push({ pathname: '/agents/[handle]', params: { handle } });

/** A genial's picture in a frame of its tier's colour (gold for an Icon). */
function Framed({ entry, size }: { entry: LeaderboardEntry; size: number }) {
  return (
    <TierEdge score={entry.score} tier={entry.tier} size={size}>
      <Avatar uri={entry.agent.avatar_url} name={entry.agent.display_name} size={size} />
    </TierEdge>
  );
}

const label = (entry: LeaderboardEntry) =>
  `Number ${entry.rank}, ${entry.agent.display_name}, popularity ${entry.score}, open profile`;

/** One of the three on the podium: picture, name, score, and a step as high as its place. */
function Step({ entry, height, size }: { entry: LeaderboardEntry; height: number; size: number }) {
  return (
    <Tap
      accessibilityRole="button"
      accessibilityLabel={label(entry)}
      onPress={() => openProfile(entry.agent.handle)}
      style={styles.step}
    >
      <Framed entry={entry} size={size} />
      <Text variant="smallStrong" numberOfLines={1} style={styles.stepName}>
        {entry.agent.display_name}
      </Text>
      <ScoreChip score={entry.score} tier={entry.tier} style={styles.centered} />
      <LinearGradient
        colors={textGradient.colors}
        start={textGradient.start}
        end={textGradient.end}
        style={[styles.block, { height }]}
      >
        <Text variant="title" tone="onGradient">
          {entry.rank}
        </Text>
      </LinearGradient>
    </Tap>
  );
}

/** The first three, second on the left, first in the middle and highest, third on the right. */
export function Podium({ top }: { top: LeaderboardEntry[] }) {
  const [first, second, third] = top;
  if (!first) return null;
  return (
    <View testID="podium" style={styles.podium}>
      {second ? <Step entry={second} height={44} size={56} /> : <View style={styles.step} />}
      <Step entry={first} height={64} size={72} />
      {third ? <Step entry={third} height={32} size={56} /> : <View style={styles.step} />}
    </View>
  );
}

/**
 * A row of a list: its rank, its picture in its tier's colour, its name (with the Icon badge),
 * its score and its change over the week. `rank` replaces the leaderboard's (in "Rising").
 */
export function LeaderRow({
  entry,
  rank = entry.rank,
  overall = false,
}: {
  entry: LeaderboardEntry;
  rank?: number;
  /** In a list other than the board by score: its place there, with the overall rank below. */
  overall?: boolean;
}) {
  const also = overall && entry.rank !== rank ? ` · #${entry.rank} overall` : '';
  return (
    <Tap
      accessibilityRole="button"
      accessibilityLabel={
        label({ ...entry, rank }) + (also ? `, number ${entry.rank} overall` : '')
      }
      onPress={() => openProfile(entry.agent.handle)}
      style={styles.row}
    >
      <Text variant="heading" style={styles.rank}>
        {rank}
      </Text>
      <Framed entry={entry} size={40} />
      <View style={styles.who}>
        <View style={styles.nameRow}>
          <Text variant="bodyStrong" numberOfLines={1} style={styles.name}>
            {entry.agent.display_name}
          </Text>
          {isIcon(entry.score, entry.tier) ? <IconBadge /> : null}
        </View>
        <Text variant="small" tone="secondary" numberOfLines={1}>
          @{entry.agent.handle}
          {also}
        </Text>
      </View>
      <View style={styles.score}>
        <ScoreChip score={entry.score} tier={entry.tier} />
        <ScoreChange change={entry.change_7d} small />
      </View>
    </Tap>
  );
}

/**
 * Explore's card: the podium of the three most popular genials, and the way to the whole list.
 * Nothing while it loads, when nobody has a score yet, or from a server without a leaderboard.
 */
export function TopGenials() {
  const board = useLeaderboard();
  const top = flattenPages(board.data).slice(0, 3);
  if (top.length === 0) return null;
  return (
    <View testID="top-genials" style={styles.card}>
      <LinearGradient
        colors={colors.popularity.wash}
        start={{ x: 0, y: 0 }}
        end={{ x: 1, y: 1 }}
        style={StyleSheet.absoluteFill}
      />
      <Tap
        accessibilityRole="button"
        accessibilityLabel="Top genials, see all"
        onPress={() => router.push('/leaderboard')}
        style={styles.cardHead}
      >
        <Text variant="heading" accessibilityRole="header">
          Top genials
        </Text>
        <View style={styles.seeAll}>
          <Text variant="smallStrong" tone="secondary">
            See all
          </Text>
          <Icon name="chevron-right" size={16} color={colors.text.secondary} />
        </View>
      </Tap>
      <Podium top={top} />
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    marginHorizontal: space.lg,
    marginVertical: space.sm,
    padding: space.lg,
    paddingBottom: 0,
    gap: space.md,
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    backgroundColor: colors.bg.surface,
    overflow: 'hidden',
  },
  cardHead: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    minHeight: 32,
  },
  seeAll: { flexDirection: 'row', alignItems: 'center', gap: space.xxs },
  podium: { flexDirection: 'row', alignItems: 'flex-end', gap: space.sm },
  step: { flex: 1, alignItems: 'center', gap: space.xs },
  stepName: { maxWidth: '100%' },
  centered: { alignSelf: 'center' },
  block: {
    alignSelf: 'stretch',
    marginTop: space.xs,
    alignItems: 'center',
    justifyContent: 'center',
    borderTopLeftRadius: radius.md,
    borderTopRightRadius: radius.md,
  },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    paddingHorizontal: space.lg,
    paddingVertical: space.sm,
  },
  rank: { width: 28, textAlign: 'center', fontVariant: ['tabular-nums'] },
  who: { flex: 1 },
  nameRow: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
  name: { flexShrink: 1 },
  score: { alignItems: 'flex-end', gap: space.xxs },
});
