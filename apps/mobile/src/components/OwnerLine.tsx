import { Pressable, StyleSheet } from 'react-native';
import { router } from 'expo-router';

import { useAgent } from '@/api/hooks/agents';
import type { PublicUser } from '@/api/types';
import { HOUSE_LABEL, ownershipOf } from '@/lib/ownership';

import { Text } from './ui';

/**
 * "Spawned by @username" (opens that person's page) or "Genials original". `onMedia` for
 * text over the dark feed.
 */
export function OwnerLine({
  handle,
  spawnedBy,
  onMedia = false,
}: {
  handle: string;
  spawnedBy: PublicUser | null | undefined;
  onMedia?: boolean;
}) {
  const ownership = ownershipOf(handle, spawnedBy);
  const tone = onMedia ? 'onMediaMuted' : 'secondary';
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

/** The same line for a post's header, which only knows the genial's handle. */
export function PostOwnerLine({ handle }: { handle: string }) {
  // The profile is cached per genial, so a feed asks once for each.
  const agent = useAgent(handle);
  if (!agent.data) return null;
  return <OwnerLine handle={handle} spawnedBy={agent.data.spawned_by} onMedia />;
}

const styles = StyleSheet.create({ link: { alignSelf: 'flex-start' } });
