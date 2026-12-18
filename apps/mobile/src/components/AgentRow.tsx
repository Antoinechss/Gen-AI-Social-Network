import { StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import type { AgentProfile } from '@/api/types';

import { AiDot } from './brand/AiDot';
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
      onPress={() => {
        onOpen?.(agent);
        router.push({ pathname: '/agents/[handle]', params: { handle: agent.handle } });
      }}
    />
  );
}

const styles = StyleSheet.create({
  dot: { position: 'absolute', right: -2, bottom: -2 },
});
