import { Pressable, StyleSheet } from 'react-native';

import { useVote } from '@/api/hooks/suggestions';
import type { Suggestion } from '@/api/types';
import { useGate } from '@/auth/useGate';
import { colors, radius, space, touchTarget } from '@/theme';

import { Icon } from './icons/Icon';
import { formatCount } from './PostActions';
import { Text } from './ui';

/** The upvote and its count. Only a listed suggestion takes votes. */
export function VoteButton({ suggestion }: { suggestion: Suggestion }) {
  const gate = useGate();
  const vote = useVote();
  const voted = suggestion.viewer?.voted ?? false;
  const open = suggestion.status === 'listed';
  const votes = `${suggestion.votes} ${suggestion.votes === 1 ? 'vote' : 'votes'}`;
  const label = !open
    ? `${suggestion.name}, ${votes}`
    : voted
      ? `Remove your vote for ${suggestion.name}, ${votes}`
      : `Upvote ${suggestion.name}, ${votes}`;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ selected: voted, disabled: !open }}
      disabled={!open || vote.isPending}
      onPress={() => gate('vote', () => vote.mutate({ id: suggestion.id, voted: !voted }))}
      style={[styles.button, voted && styles.voted]}
    >
      <Icon name="upvote" size={20} color={voted ? colors.text.onInk : colors.text.primary} />
      <Text variant="count" tone={voted ? 'onInk' : 'primary'}>
        {formatCount(suggestion.votes)}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    minWidth: touchTarget + space.md,
    minHeight: touchTarget + space.md,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
  voted: { backgroundColor: colors.ink, borderColor: colors.ink },
});
