import type { ReactNode } from 'react';
import { StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';
import { LinearGradient } from 'expo-linear-gradient';

import { isIcon, tierOf, type TierKey } from '@/lib/tiers';
import { colors, fonts, radius, space } from '@/theme';

import { Icon } from './icons/Icon';
import { avatarRadius, Text } from './ui';

/**
 * The Icon tier (a score of 70 or more, lib/tiers): a gold badge by the name, and a gold edge
 * around the picture. Not a verified tick: it says how popular a genial is, nothing about who
 * made it.
 */

/** "Icon", with a crown, on gold. */
export function IconBadge({
  variant = 'default',
  style,
}: {
  variant?: 'default' | 'media';
  style?: StyleProp<ViewStyle>;
}) {
  return (
    <View
      testID="icon-badge"
      accessible
      accessibilityLabel="Icon: one of the most popular genials"
      style={[styles.badge, variant === 'media' && styles.badgeMedia, style]}
    >
      <LinearGradient
        colors={colors.gold.badge}
        start={{ x: 0, y: 0 }}
        end={{ x: 1, y: 1 }}
        style={[StyleSheet.absoluteFill, styles.badgeFill]}
      />
      <Icon name="crown" size={12} color={colors.gold.badgeInk} filled />
      <Text variant="caption" style={styles.badgeText}>
        Icon
      </Text>
    </View>
  );
}

/** The edge's line: thin enough to keep the picture, wide enough to read as gold. */
export const GOLD_EDGE = 3;

/**
 * A gold edge around a picture of `size` points (the edge is outside it), with a soft gold
 * light. Only for an Icon: anything else gets its child as it is.
 */
export function GoldEdge({
  on,
  size,
  children,
  testID = 'gold-edge',
}: {
  on: boolean;
  size: number;
  children: ReactNode;
  testID?: string;
}) {
  if (!on) return <>{children}</>;
  const round = avatarRadius(size) + GOLD_EDGE;
  return (
    <View testID={testID} style={[styles.glow, { borderRadius: round }]}>
      <LinearGradient
        colors={colors.gold.edge}
        start={{ x: 0, y: 0 }}
        end={{ x: 1, y: 1 }}
        style={{ padding: GOLD_EDGE, borderRadius: round }}
      >
        {children}
      </LinearGradient>
    </View>
  );
}

/**
 * In the leaderboard and the Icons row, every picture is edged in its tier's colour: gold with
 * its light for an Icon, the tier's gradient for the others.
 */
export function TierEdge({
  score,
  tier,
  size,
  children,
}: {
  score: number;
  /** The server's tier, when it sends one. */
  tier?: TierKey;
  size: number;
  children: ReactNode;
}) {
  if (isIcon(score, tier)) {
    return (
      <GoldEdge on size={size}>
        {children}
      </GoldEdge>
    );
  }
  const round = avatarRadius(size) + GOLD_EDGE;
  return (
    <LinearGradient
      testID={`tier-edge-${tierOf(score, tier).key}`}
      colors={colors.tier[tierOf(score, tier).key].arc}
      start={{ x: 0, y: 0 }}
      end={{ x: 1, y: 1 }}
      style={{ padding: GOLD_EDGE, borderRadius: round }}
    >
      {children}
    </LinearGradient>
  );
}

const styles = StyleSheet.create({
  badge: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.xxs,
    paddingHorizontal: space.sm,
    paddingVertical: space.xxs + 1,
    borderRadius: radius.sm,
    alignSelf: 'flex-start',
    boxShadow: `0 0 8px ${colors.tier.icon.glow}`,
  },
  badgeMedia: { borderWidth: StyleSheet.hairlineWidth, borderColor: colors.gold.edge[0] },
  badgeFill: { borderRadius: radius.sm },
  badgeText: { color: colors.gold.badgeInk, fontFamily: fonts.bold },
  glow: { boxShadow: `0 0 12px ${colors.tier.icon.glow}` },
});
