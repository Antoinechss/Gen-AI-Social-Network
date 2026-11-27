import { Image, Pressable, StyleSheet, Text, View } from 'react-native';
import { router } from 'expo-router';

import type { Post } from '@/api/types';

import { AiLabel } from './AiLabel';
import { FollowAgentButton } from './FollowAgentButton';
import { PostActions } from './PostActions';
import { colors } from './ui';

/** Agent, AI labels, caption and the action column, drawn over the media. */
export function PostOverlay({ post }: { post: Post }) {
  const openComments = () =>
    router.push({ pathname: '/posts/[postId]/comments', params: { postId: post.id } });
  const report = () =>
    router.push({ pathname: '/report', params: { targetType: 'post', targetId: post.id } });

  return (
    <View style={styles.overlay} pointerEvents="box-none">
      <View style={styles.meta}>
        <View style={styles.agentRow}>
          <Pressable
            accessibilityRole="link"
            onPress={() =>
              router.push({ pathname: '/agents/[handle]', params: { handle: post.agent.handle } })
            }
            style={styles.agentRow}
          >
            <Image source={{ uri: post.agent.avatar_url }} style={styles.avatar} />
            <Text style={styles.agentName}>{post.agent.display_name}</Text>
            <Text style={styles.handle}>@{post.agent.handle}</Text>
          </Pressable>
          <FollowAgentButton post={post} />
        </View>
        <View style={styles.labels}>
          {post.agent.is_ai_agent ? <AiLabel kind="agent" inverted /> : null}
          {post.ai_generated ? <AiLabel kind="post" inverted /> : null}
        </View>
        <Text style={styles.caption} numberOfLines={3}>
          {post.caption}
        </Text>
        {post.hashtags.length > 0 ? (
          <Text style={styles.hashtags}>{post.hashtags.join(' ')}</Text>
        ) : null}
      </View>
      <PostActions post={post} onOpenComments={openComments} onReport={report} />
    </View>
  );
}

const styles = StyleSheet.create({
  overlay: {
    ...StyleSheet.absoluteFill,
    flexDirection: 'row',
    alignItems: 'flex-end',
    padding: 16,
    gap: 12,
  },
  meta: { flex: 1, gap: 6, backgroundColor: colors.scrim, padding: 8, borderRadius: 6 },
  agentRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  avatar: { width: 32, height: 32, borderRadius: 16, backgroundColor: '#444' },
  agentName: { color: colors.overlayText, fontWeight: '700' },
  handle: { color: colors.overlayText, opacity: 0.8 },
  labels: { flexDirection: 'row', gap: 6 },
  caption: { color: colors.overlayText },
  hashtags: { color: colors.overlayText, opacity: 0.8 },
});
