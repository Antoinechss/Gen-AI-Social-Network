import { StyleSheet, View } from 'react-native';

import type { RecentGenial } from '@/lib/recentSearches';
import { colors, space } from '@/theme';

import { Avatar, IconButton, ListRow, Tap, Text } from './ui';

/**
 * What the field shows while it has the keyboard and nothing typed: the last genials the
 * reader searched for or opened from a search, newest first, each with a way to drop it.
 */
export function RecentSearches({
  items,
  onOpen,
  onRemove,
  onClear,
}: {
  items: RecentGenial[];
  onOpen: (genial: RecentGenial) => void;
  onRemove: (handle: string) => void;
  onClear: () => void;
}) {
  if (items.length === 0) {
    return (
      <View style={styles.empty}>
        <Text tone="secondary">Genials you search for show up here.</Text>
      </View>
    );
  }
  return (
    <View>
      <View style={styles.header}>
        <Text variant="heading">Recent</Text>
        <Tap accessibilityRole="button" accessibilityLabel="Clear all" onPress={onClear}>
          <Text variant="bodyStrong">Clear all</Text>
        </Tap>
      </View>
      {items.map((genial) => (
        <ListRow
          key={genial.handle}
          title={genial.name}
          subtitle={`@${genial.handle}`}
          left={<Avatar uri={genial.avatar} name={genial.name} size={44} />}
          right={
            <IconButton
              icon="close"
              size={18}
              color={colors.text.secondary}
              label={`Remove ${genial.name} from recent searches`}
              onPress={() => onRemove(genial.handle)}
            />
          }
          onPress={() => onOpen(genial)}
        />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: space.lg,
    paddingTop: space.sm,
  },
  empty: { padding: space.lg },
});
