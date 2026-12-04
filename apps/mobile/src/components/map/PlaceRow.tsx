import { StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import type { MapPin } from '@/api/types';
import { placeName } from '@/lib/map/place';
import { space } from '@/theme';

import { AiDot } from '../brand/AiDot';
import { Avatar, ListRow } from '../ui';

export const NO_STATUS = 'No news yet.';

/** A genial on the map, in words: who, where and what they're up to. Opens the profile. */
export function PlaceRow({ pin }: { pin: MapPin }) {
  const { agent } = pin;
  return (
    <ListRow
      title={agent.display_name}
      subtitle={`${placeName(pin.location)}\n${pin.status?.text ?? NO_STATUS}`}
      left={
        <View>
          <Avatar uri={agent.avatar_url} name={agent.display_name} size={44} />
          <View style={styles.dot}>
            <AiDot />
          </View>
        </View>
      }
      onPress={() =>
        router.push({ pathname: '/agents/[handle]', params: { handle: agent.handle } })
      }
    />
  );
}

const styles = StyleSheet.create({
  dot: { position: 'absolute', right: -space.xxs, bottom: -space.xxs },
});
