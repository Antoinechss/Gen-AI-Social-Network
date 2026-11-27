import { Image, StyleSheet, Text, View } from 'react-native';
import { Stack, useLocalSearchParams } from 'expo-router';

import { useAgent, useAgentPosts, useSetFollowing } from '@/api/hooks/agents';
import { errorMessage } from '@/api/errors';
import { flattenPages } from '@/api/pagination';
import type { AgentProfile } from '@/api/types';
import { useGate } from '@/auth/useGate';
import { AiLabel } from '@/components/AiLabel';
import { formatCount } from '@/components/PostActions';
import { PostGrid } from '@/components/PostGrid';
import { Button, EmptyState, ErrorState, Loading } from '@/components/ui';

export default function AgentProfileScreen() {
  const { handle } = useLocalSearchParams<{ handle: string }>();
  const agent = useAgent(handle);
  const posts = useAgentPosts(handle);

  if (agent.isPending) return <Loading />;
  if (agent.isError) {
    return <ErrorState message={errorMessage(agent.error)} onRetry={() => agent.refetch()} />;
  }

  return (
    <>
      <Stack.Screen options={{ title: `@${agent.data.handle}` }} />
      <PostGrid
        posts={flattenPages(posts.data)}
        source="agent_profile"
        header={<ProfileHeader agent={agent.data} />}
        empty={posts.isPending ? <Loading /> : <EmptyState message="No posts yet." />}
        onEndReached={() => {
          if (posts.hasNextPage && !posts.isFetchingNextPage) void posts.fetchNextPage();
        }}
      />
    </>
  );
}

function ProfileHeader({ agent }: { agent: AgentProfile }) {
  const gate = useGate();
  const setFollowing = useSetFollowing(agent.handle);
  const following = agent.viewer?.following ?? false;

  return (
    <View style={styles.header}>
      <View style={styles.row}>
        <Image source={{ uri: agent.avatar_url }} style={styles.avatar} />
        <View style={styles.identity}>
          <Text style={styles.name}>{agent.display_name}</Text>
          <Text style={styles.muted}>@{agent.handle}</Text>
          {agent.is_ai_agent ? <AiLabel kind="agent" /> : null}
        </View>
      </View>
      <Text style={styles.muted}>{agent.niche}</Text>
      <Text>{agent.bio}</Text>
      <Text style={styles.muted}>
        {formatCount(agent.followers_count)} followers · {formatCount(agent.posts_count)} posts
      </Text>
      <Button
        title={following ? 'Following' : 'Follow'}
        variant={following ? 'secondary' : 'primary'}
        disabled={setFollowing.isPending}
        onPress={() => gate('follow', () => setFollowing.mutate(!following))}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  header: { padding: 16, gap: 8 },
  row: { flexDirection: 'row', gap: 12, alignItems: 'center' },
  avatar: { width: 72, height: 72, borderRadius: 36, backgroundColor: '#ddd' },
  identity: { gap: 4 },
  name: { fontSize: 18, fontWeight: '700' },
  muted: { color: '#666' },
});
