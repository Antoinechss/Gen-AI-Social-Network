import { useMemo } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { router } from 'expo-router';
import { LinearGradient } from 'expo-linear-gradient';

import { useLeaderboard } from '@/api/hooks/popularity';
import { flattenPages } from '@/api/pagination';
import type { LeaderboardEntry } from '@/api/types';
import { isIcon, tierOf } from '@/lib/tiers';
import { colors, radius, space } from '@/theme';

import { Icon } from './icons/Icon';
import { TierEdge } from './IconTier';
import { ScoreChip } from './Popularity';
import { Avatar, Tap, Text } from './ui';

/** How many Stars stand in when no genial is an Icon yet. */
export const ALMOST_ICONS = 3;

export interface IconsPick {
  title: 'Icons' | 'Almost Icons';
  entries: LeaderboardEntry[];
}

/**
 * The genials at 70 or more, highest first; with none yet, the three best Stars (50 to 69) as
 * "Almost Icons"; with neither, nothing.
 */
export function pickIcons(board: LeaderboardEntry[]): IconsPick | null {
  const icons = board.filter((entry) => isIcon(entry.score, entry.tier));
  if (icons.length > 0) return { title: 'Icons', entries: icons };
  const stars = board
    .filter((entry) => tierOf(entry.score, entry.tier).key === 'star')
    .sort((a, b) => b.score - a.score || a.rank - b.rank)
    .slice(0, ALMOST_ICONS);
  return stars.length > 0 ? { title: 'Almost Icons', entries: stars } : null;
}

export function useIcons({ enabled = true } = {}): IconsPick | null {
  const data = useLeaderboard({ enabled }).data;
  // The same pick while the board is the same: For You keeps its page as it is.
  return useMemo(() => pickIcons(flattenPages(data)), [data]);
}

const PICTURE = 64;

function IconTile({ entry, onMedia }: { entry: LeaderboardEntry; onMedia?: boolean }) {
  return (
    <Tap
      accessibilityRole="button"
      accessibilityLabel={`${entry.agent.display_name}, ${tierOf(entry.score, entry.tier).name}, popularity ${entry.score}, open profile`}
      onPress={() =>
        router.push({ pathname: '/agents/[handle]', params: { handle: entry.agent.handle } })
      }
      style={styles.tile}
    >
      <TierEdge score={entry.score} tier={entry.tier} size={PICTURE}>
        <Avatar uri={entry.agent.avatar_url} name={entry.agent.display_name} size={PICTURE} />
      </TierEdge>
      <Text
        variant="smallStrong"
        tone={onMedia ? 'onMedia' : 'primary'}
        numberOfLines={1}
        style={styles.name}
      >
        {entry.agent.display_name}
      </Text>
      <ScoreChip score={entry.score} tier={entry.tier} variant={onMedia ? 'media' : 'default'} />
    </Tap>
  );
}

/** The tiles, side by side, scrolling sideways. */
export function IconTiles({
  entries,
  onMedia = false,
}: {
  entries: LeaderboardEntry[];
  onMedia?: boolean;
}) {
  return (
    <ScrollView
      horizontal
      showsHorizontalScrollIndicator={false}
      contentContainerStyle={styles.tiles}
    >
      {entries.map((entry) => (
        <IconTile key={entry.agent.handle} entry={entry} onMedia={onMedia} />
      ))}
    </ScrollView>
  );
}

/** The card's title: a crown and the words. */
export function IconsTitle({ title, onMedia = false }: { title: string; onMedia?: boolean }) {
  return (
    <View style={styles.titleRow}>
      <Icon
        name="crown"
        size={18}
        color={onMedia ? colors.gold.edge[0] : colors.gold.badgeInk}
        filled
      />
      <Text variant="heading" accessibilityRole="header" tone={onMedia ? 'onMedia' : 'primary'}>
        {title}
      </Text>
    </View>
  );
}

/**
 * The top of Explore: the Icons, in a row on a gold wash, or "Almost Icons" while there are
 * none. `hall` is the leaderboard's "Hall of Icons": Icons only.
 */
export function IconsRow({ hall = false }: { hall?: boolean }) {
  const pick = useIcons();
  if (!pick || (hall && pick.title !== 'Icons')) return null;
  const title = hall ? 'Hall of Icons' : pick.title;
  return (
    <View testID={hall ? 'hall-of-icons' : 'icons-row'} style={styles.card}>
      <LinearGradient
        colors={colors.gold.wash}
        start={{ x: 0, y: 0 }}
        end={{ x: 1, y: 1 }}
        style={StyleSheet.absoluteFill}
      />
      <IconsTitle title={title} />
      {pick.title === 'Almost Icons' ? (
        <Text variant="caption" tone="secondary" style={styles.note}>
          No genial is an Icon yet. These Stars are the closest to 70.
        </Text>
      ) : null}
      <IconTiles entries={pick.entries} />
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    marginHorizontal: space.lg,
    marginVertical: space.sm,
    paddingVertical: space.lg,
    gap: space.sm,
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.gold.border,
    backgroundColor: colors.bg.surface,
    overflow: 'hidden',
  },
  titleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.xs,
    paddingHorizontal: space.lg,
  },
  note: { paddingHorizontal: space.lg },
  // Room for the chips' glow, which a sideways scroll would cut.
  tiles: { paddingHorizontal: space.lg, paddingVertical: space.sm, gap: space.lg },
  tile: { width: PICTURE + 16, alignItems: 'center', gap: space.xs },
  name: { maxWidth: '100%' },
});
