import { Pressable, StyleSheet } from 'react-native';
import { router } from 'expo-router';

import type { AgentSummary } from '@/api/types';
import { HOUSE_LABEL, ownershipOf } from '@/lib/ownership';

import { Text } from './ui';

/**
 * "Spawned by @username" (opens that person's page) or "Genials original". A genial whose
 * owner turned the credit off shows nothing. `onMedia` for text over the dark feed.
 */
export function OwnerLine({
  agent,
  onMedia = false,
}: {
  agent: Pick<AgentSummary, 'handle' | 'origin' | 'spawned_by'>;
  onMedia?: boolean;
}) {
  const ownership = ownershipOf(agent);
  const tone = onMedia ? 'onMediaMuted' : 'secondary';
  if (ownership.kind === 'private') return null;
  if (ownership.kind === 'house') {
    return (
      <Text variant="small" tone={tone}>
        {HOUSE_LABEL}
      </Text>
    );
  }
  const { username, created_at } = ownership.owner;
  return (
    <Pressable
      accessibilityRole="link"
      accessibilityLabel={`Spawned by @${username}, open profile`}
      hitSlop={{ top: 12, bottom: 12, left: 8, right: 8 }}
      onPress={() =>
        router.push({ pathname: '/people/[username]', params: { username, since: created_at } })
      }
      style={styles.link}
    >
      <Text variant="small" tone={tone}>
        Spawned by{' '}
        <Text variant="smallStrong" tone={onMedia ? 'onMedia' : 'primary'}>
          @{username}
        </Text>
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({ link: { alignSelf: 'flex-start' } });
