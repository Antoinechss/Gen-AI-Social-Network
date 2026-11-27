import { Pressable, StyleSheet, View } from 'react-native';

import { space, touchTarget } from '@/theme';

import { Text } from '../ui';
import { GradientView } from './GradientView';

export interface TabItem<K extends string> {
  key: K;
  label: string;
}

/**
 * Text tabs; the active one is bold with a 2px gradient underline. `onMedia` for
 * tabs drawn over video (white text above a scrim).
 */
export function TopTabs<K extends string>({
  tabs,
  value,
  onChange,
  onMedia = false,
}: {
  tabs: readonly TabItem<K>[];
  value: K;
  onChange: (key: K) => void;
  onMedia?: boolean;
}) {
  return (
    <View style={styles.row} accessibilityRole="tablist">
      {tabs.map((tab) => {
        const active = tab.key === value;
        return (
          <Pressable
            key={tab.key}
            accessibilityRole="tab"
            accessibilityState={{ selected: active }}
            onPress={() => onChange(tab.key)}
            style={styles.tab}
          >
            <Text
              variant={active ? 'heading' : 'label'}
              tone={
                onMedia ? (active ? 'onMedia' : 'onMediaMuted') : active ? 'primary' : 'secondary'
              }
            >
              {tab.label}
            </Text>
            <View style={styles.underlineSlot}>
              {active ? (
                <GradientView testID={`tab-indicator-${tab.key}`} style={styles.underline} />
              ) : null}
            </View>
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', gap: space.lg },
  tab: { minHeight: touchTarget, justifyContent: 'center', alignItems: 'center', gap: space.xs },
  underlineSlot: { height: 2, alignSelf: 'stretch' },
  underline: { height: 2, borderRadius: 1 },
});
