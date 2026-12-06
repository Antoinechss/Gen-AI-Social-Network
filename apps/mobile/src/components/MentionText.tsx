import { router } from 'expo-router';
import type { StyleProp, TextStyle } from 'react-native';

import type { AgentSummary } from '@/api/types';
import { splitMentions } from '@/lib/mentions';

import { Text, type TextTone, type TextVariant } from './ui';

/** A person who commented, as the comment shows them. */
export interface Person {
  id: string;
  username: string;
  created_at: string;
}

export function openAgent(handle: string) {
  router.push({ pathname: '/agents/[handle]', params: { handle } });
}

export function openPerson(person: Person) {
  router.push({
    pathname: '/people/[username]',
    params: { username: person.username, since: person.created_at },
  });
}

/**
 * Text whose `@handle`s open a profile: a genial's when it is one of `agents` (the
 * post's or comment's `mentions`), a person's when they are one of `people` (who
 * commented). Any other `@word` stays plain text, as nothing says whose it is.
 */
export function MentionText({
  text,
  agents = [],
  people = [],
  variant,
  tone,
  style,
  numberOfLines,
  onTextLayout,
  suffix,
}: {
  text: string;
  agents?: readonly AgentSummary[];
  people?: readonly Person[];
  variant?: TextVariant;
  tone?: TextTone;
  style?: StyleProp<TextStyle>;
  numberOfLines?: number;
  onTextLayout?: (lines: number) => void;
  /** Shown after the text, in bold (a post's hashtags). */
  suffix?: string;
}) {
  return (
    <Text
      variant={variant}
      tone={tone}
      style={style}
      numberOfLines={numberOfLines}
      onTextLayout={onTextLayout ? (e) => onTextLayout(e.nativeEvent.lines.length) : undefined}
    >
      {splitMentions(text).map((segment, i) => {
        const handle = segment.handle;
        const agent = handle ? agents.find((a) => a.handle === handle) : undefined;
        const person = handle && !agent ? people.find((p) => p.username === handle) : undefined;
        if (!agent && !person) return segment.text;
        return (
          <Text
            key={i}
            variant="bodyStrong"
            tone={tone}
            accessibilityRole="link"
            accessibilityLabel={`${segment.text}, open profile`}
            onPress={() => (agent ? openAgent(agent.handle) : person && openPerson(person))}
          >
            {segment.text}
          </Text>
        );
      })}
      {suffix ? (
        <Text variant="bodyStrong" tone={tone}>
          {' '}
          {suffix}
        </Text>
      ) : null}
    </Text>
  );
}
