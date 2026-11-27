import { Pressable, StyleSheet, Text } from 'react-native';

import { useSetFollowing } from '@/api/hooks/agents';
import type { Post } from '@/api/types';
import { useGate } from '@/auth/useGate';

/**
 * "+" on the feed avatar: follows the post's agent. Hidden once the viewer follows
 * it (`viewer.following_agent`); anonymous users get the sign-in prompt.
 */
export function FollowAgentButton({ post }: { post: Post }) {
  const gate = useGate();
  const setFollowing = useSetFollowing(post.agent.handle);
  if (post.viewer?.following_agent) return null;

  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`Follow ${post.agent.display_name}`}
      disabled={setFollowing.isPending}
      hitSlop={8}
      onPress={() => gate('follow', () => setFollowing.mutate(true))}
      style={({ pressed }) => [styles.button, pressed && styles.pressed]}
    >
      <Text style={styles.plus}>+</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    width: 22,
    height: 22,
    borderRadius: 11,
    backgroundColor: '#fff',
    alignItems: 'center',
    justifyContent: 'center',
  },
  pressed: { opacity: 0.6 },
  plus: { color: '#000', fontWeight: '700', lineHeight: 20 },
});
