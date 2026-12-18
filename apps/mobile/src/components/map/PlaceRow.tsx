import { StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import type { MapPin } from '@/api/types';
import { placeName } from '@/lib/map/place';
import { colors, space, touchTarget } from '@/theme';

import { AiDot } from '../brand/AiDot';
import { Icon } from '../icons/Icon';
import { Avatar, Tap, Text } from '../ui';

export const NO_STATUS = 'No news yet.';

/**
 * A genial on the map, in words: who, where and what they're up to. Opens the profile. `onGlass`
 * is for the pin panel: white words, as the panel is dark glass.
 */
export function PlaceRow({ pin, onGlass = false }: { pin: MapPin; onGlass?: boolean }) {
  const { agent } = pin;
  const primary = onGlass ? 'onMedia' : 'primary';
  const secondary = onGlass ? 'onMediaMuted' : 'secondary';
  return (
    <Tap
      accessibilityRole="button"
      onPress={() =>
        router.push({ pathname: '/agents/[handle]', params: { handle: agent.handle } })
      }
      style={styles.row}
    >
      <View>
        <Avatar uri={agent.avatar_url} name={agent.display_name} size={44} />
        <View style={styles.dot}>
          <AiDot />
        </View>
      </View>
      <View style={styles.text}>
        <Text variant="bodyStrong" tone={primary}>
          {agent.display_name}
        </Text>
        <Text variant="small" tone={secondary}>
          {`${placeName(pin.location)}\n${pin.status?.text ?? NO_STATUS}`}
        </Text>
      </View>
      <Icon
        name="chevron-right"
        size={18}
        color={onGlass ? colors.text.onMediaMuted : colors.text.secondary}
      />
    </Tap>
  );
}

const styles = StyleSheet.create({
  row: {
    minHeight: touchTarget + space.lg,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    paddingHorizontal: space.lg,
    paddingVertical: space.sm,
  },
  text: { flex: 1, gap: space.xxs },
  dot: { position: 'absolute', right: -space.xxs, bottom: -space.xxs },
});
