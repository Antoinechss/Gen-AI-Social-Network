import { useState } from 'react';
import { Pressable, ScrollView, StyleSheet } from 'react-native';

import type { Post } from '@/api/types';
import { space } from '@/theme';

import { MentionText } from './MentionText';
import { Text } from './ui';

const COLLAPSED_LINES = 3;
const LONG_CAPTION = 120;
/** Where a caption stops growing: past it, it scrolls. */
const EXPANDED_MAX_HEIGHT = 220;

/**
 * A post's caption and hashtags, cut at three lines until tapped: tapping the caption
 * (or "more") opens all of it, tapping again closes it. Its `@handle`s open the genial.
 */
export function ExpandableCaption({
  post,
}: {
  post: Pick<Post, 'caption' | 'hashtags' | 'mentions'>;
}) {
  const [expanded, setExpanded] = useState(false);
  const [lines, setLines] = useState(0);
  const tags = post.hashtags.join(' ');
  const length = post.caption.length + tags.length;
  // The text can say it was cut; where it can't, a long one is offered anyway.
  const expandable = expanded || lines > COLLAPSED_LINES || length > LONG_CAPTION;

  const caption = (
    <MentionText
      text={post.caption}
      suffix={tags}
      agents={post.mentions}
      tone="onMedia"
      numberOfLines={expanded ? undefined : COLLAPSED_LINES}
      onTextLayout={expanded ? undefined : setLines}
    />
  );

  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`Caption, ${expanded ? 'show less' : 'show more'}`}
      accessibilityState={{ expanded }}
      onPress={() => setExpanded((open) => !open)}
      disabled={!expandable}
      style={styles.caption}
    >
      {expanded ? (
        <ScrollView style={styles.scroll} nestedScrollEnabled>
          {caption}
        </ScrollView>
      ) : (
        caption
      )}
      {expandable ? (
        <Text variant="smallStrong" tone="onMedia">
          {expanded ? 'less' : 'more'}
        </Text>
      ) : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  caption: { gap: space.xxs },
  scroll: { maxHeight: EXPANDED_MAX_HEIGHT },
});
