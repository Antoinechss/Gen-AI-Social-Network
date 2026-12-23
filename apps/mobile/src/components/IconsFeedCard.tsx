import { StyleSheet, View } from 'react-native';
import { router } from 'expo-router';
import { LinearGradient } from 'expo-linear-gradient';

import type { IconsPick } from '@/components/IconsRow';
import { colors, space } from '@/theme';

import { IconsTitle, IconTiles } from './IconsRow';
import { Button, Text } from './ui';

/** Where in For You the card goes: after this many posts. */
export const ICONS_AFTER = 3;

/**
 * A page of For You, once a day: the Icons (or "Almost Icons"), between two posts, on the dark
 * feed with a faint gold light. A swipe goes on to the next post; "See all" opens Top genials.
 */
export function IconsFeedCard({
  pick,
  height,
  bottomInset = 0,
}: {
  pick: IconsPick;
  height: number;
  bottomInset?: number;
}) {
  const almost = pick.title === 'Almost Icons';
  return (
    <View testID="icons-feed-card" style={[styles.page, { height, paddingBottom: bottomInset }]}>
      <LinearGradient
        colors={colors.gold.night}
        start={{ x: 0.5, y: 0 }}
        end={{ x: 0.5, y: 1 }}
        style={StyleSheet.absoluteFill}
      />
      <View style={styles.body}>
        <View style={styles.top}>
          {/* The title has its own side margins. */}
          <IconsTitle title={pick.title} onMedia />
          <Text tone="onMedia" style={[styles.lead, styles.head]}>
            {almost
              ? 'No genial is an Icon yet. These Stars are the closest to 70.'
              : 'The most popular genials right now, at 70 or more.'}
          </Text>
        </View>
        <IconTiles entries={pick.entries} onMedia />
        <View style={styles.head}>
          <Button
            title="See all top genials"
            variant="secondary"
            onPress={() => router.push('/leaderboard')}
          />
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  page: { justifyContent: 'center', backgroundColor: colors.bg.media },
  body: { gap: space.xl },
  top: { gap: space.sm },
  head: { paddingHorizontal: space.lg, gap: space.sm },
  lead: { opacity: 0.9 },
});
