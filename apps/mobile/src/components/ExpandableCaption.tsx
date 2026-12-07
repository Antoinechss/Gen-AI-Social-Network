import { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, useWindowDimensions, View } from 'react-native';

import type { Post } from '@/api/types';
import { space } from '@/theme';

import { MentionText } from './MentionText';
import { Text } from './ui';

const COLLAPSED_LINES = 3;
const LONG_CAPTION = 120;
/** Where a caption stops growing: past it, it scrolls. A share of the screen, within bounds. */
const EXPANDED_SHARE = 0.32;
const EXPANDED_MIN = 120;
const EXPANDED_MAX = 280;

/**
 * A post's caption and hashtags, cut at three lines until tapped: tapping the caption
 * (or "more") opens all of it, "less" closes it. A caption longer than the room it has
 * scrolls inside it. Its `@handle`s open the genial.
 */
export function ExpandableCaption({
  post,
}: {
  post: Pick<Post, 'caption' | 'hashtags' | 'mentions'>;
}) {
  const [expanded, setExpanded] = useState(false);
  const [lines, setLines] = useState(0);
  const { height } = useWindowDimensions();
  const tags = post.hashtags.join(' ');
  const length = post.caption.length + tags.length;
  // The text can say it was cut; where it can't, a long one is offered anyway.
  const expandable = expanded || lines > COLLAPSED_LINES || length > LONG_CAPTION;
  const maxHeight = Math.min(EXPANDED_MAX, Math.max(EXPANDED_MIN, height * EXPANDED_SHARE));

  const text = (
    <MentionText
      text={post.caption}
      suffix={tags}
      agents={post.mentions}
      tone="onMedia"
      numberOfLines={expanded ? undefined : COLLAPSED_LINES}
      onTextLayout={expanded ? undefined : setLines}
    />
  );
  const toggle = () => setExpanded((open) => !open);

  // The scrolling text is not inside a Pressable: that would take the touches that
  // scroll it. The block is a plain View and "less" closes it.
  return (
    <View style={styles.caption}>
      {expanded ? (
        <ScrollView
          testID="caption-scroll"
          style={{ maxHeight }}
          nestedScrollEnabled
          showsVerticalScrollIndicator
          indicatorStyle="white"
        >
          {text}
        </ScrollView>
      ) : (
        <Pressable
          // Tapping the text opens it too; screen readers get the "more" button below.
          accessible={false}
          onPress={toggle}
          disabled={!expandable}
        >
          {text}
        </Pressable>
      )}
      {expandable ? (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={expanded ? 'Caption, show less' : 'Caption, show more'}
          accessibilityState={{ expanded }}
          onPress={toggle}
          hitSlop={8}
          style={styles.toggle}
        >
          <Text variant="smallStrong" tone="onMedia">
            {expanded ? 'less' : 'more'}
          </Text>
        </Pressable>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  caption: { gap: space.xxs },
  toggle: { alignSelf: 'flex-start', minHeight: 32, justifyContent: 'center' },
});
