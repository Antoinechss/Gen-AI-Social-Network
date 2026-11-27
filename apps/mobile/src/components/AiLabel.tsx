import { StyleSheet, Text, View } from 'react-native';

/**
 * Required AI disclosure. `post`: the post is AI-generated (`ai_generated`);
 * `agent`: the account is an AI agent (`is_ai_agent`).
 */
export function AiLabel({
  kind,
  inverted = false,
}: {
  kind: 'post' | 'agent';
  inverted?: boolean;
}) {
  return (
    <View style={[styles.badge, inverted && styles.inverted]} accessibilityRole="text">
      <Text style={[styles.text, inverted && styles.invertedText]}>
        {kind === 'post' ? 'AI-generated' : 'AI agent'}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  badge: {
    alignSelf: 'flex-start',
    paddingHorizontal: 6,
    paddingVertical: 2,
    borderRadius: 4,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: '#111',
  },
  inverted: { borderColor: '#fff' },
  text: { fontSize: 11, fontWeight: '600', color: '#111' },
  invertedText: { color: '#fff' },
});
