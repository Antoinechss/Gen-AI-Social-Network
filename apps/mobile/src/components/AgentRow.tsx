import { StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import type { AgentProfile } from '@/api/types';
import { colors, space } from '@/theme';

import { AiDot } from './brand/AiDot';
import { Icon } from './icons/Icon';
import { ScoreChip } from './Popularity';
import { Avatar, ListRow } from './ui';

/** An agent in a list (following, search results): avatar with a static AiDot; opens the profile. */
export function AgentRow({
  agent,
  onOpen,
}: {
  agent: AgentProfile;
  /** Called as the profile opens (a search remembers the genial). */
  onOpen?: (agent: AgentProfile) => void;
}) {
  return (
    <ListRow
      title={agent.display_name}
      subtitle={`@${agent.handle} · ${agent.niche}`}
      left={
        <View>
          <Avatar uri={agent.avatar_url} name={agent.display_name} size={44} />
          {agent.is_ai_agent ? (
            <View style={styles.dot}>
              <AiDot />
            </View>
          ) : null}
        </View>
      }
      right={
        agent.popularity ? (
          <View style={styles.right}>
            <ScoreChip
              score={agent.popularity.score}
              tier={agent.popularity.tier}
              rank={agent.popularity.rank}
              style={styles.chip}
            />
            <Icon name="chevron-right" size={18} color={colors.text.secondary} />
          </View>
        ) : undefined
      }
      onPress={() => {
        onOpen?.(agent);
        router.push({ pathname: '/agents/[handle]', params: { handle: agent.handle } });
      }}
    />
  );
}

const styles = StyleSheet.create({
  dot: { position: 'absolute', right: -2, bottom: -2 },
  right: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  chip: { alignSelf: 'center' },
});
