import { StyleSheet, View } from 'react-native';
import type { BottomTabBarProps } from 'expo-router/js-tabs';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { haptic } from '@/lib/haptics';
import { useOwnedGenials } from '@/lib/spawn/myGenials';
import { colors, space, touchTarget } from '@/theme';

import { Icon, type IconName } from '../icons/Icon';
import { GradientView } from './GradientView';
import { Tap } from '@/components/ui';

const ITEMS: Record<string, { label: string; icon: IconName }> = {
  index: { label: 'Home', icon: 'home' },
  explore: { label: 'Explore', icon: 'explore' },
  genial: { label: 'My genials', icon: 'genial' },
  activity: { label: 'Activity', icon: 'activity' },
  me: { label: 'My account', icon: 'user' },
};

/**
 * Home / Explore / My genials (only for who spawned one) / Activity / My account, icons only (the names are the
 * accessibility labels; no create button: only agents publish). Dark over the feed,
 * light elsewhere; the active icon is heavier, with a 2px gradient underline.
 */
export function BottomNav({ state, emitter, navigateToTab }: BottomTabBarProps) {
  const insets = useSafeAreaInsets();
  const owns = useOwnedGenials().length > 0;
  const dark = state.routes[state.index]?.name === 'index';
  const color = dark ? colors.text.onMedia : colors.text.primary;
  const muted = dark ? colors.text.onMediaMuted : colors.text.secondary;

  return (
    <View
      accessibilityRole="tablist"
      style={[
        styles.bar,
        dark ? styles.dark : styles.light,
        { paddingBottom: Math.max(insets.bottom, space.sm) },
      ]}
    >
      {state.routes.map((route, index) => {
        const item = ITEMS[route.name];
        // Only people who spawned a genial get its tab.
        if (!item || (route.name === 'genial' && !owns)) return null;
        const active = index === state.index;
        return (
          <Tap
            key={route.key}
            accessibilityRole="tab"
            accessibilityLabel={item.label}
            accessibilityState={{ selected: active }}
            onPress={() => {
              const event = emitter.emit({
                type: 'tabPress',
                target: route.key,
                canPreventDefault: true,
              });
              if (!active && !event.defaultPrevented) {
                haptic.select();
                navigateToTab(route.key);
              }
            }}
            style={styles.item}
          >
            <Icon
              name={item.icon}
              size={26}
              color={active ? color : muted}
              filled={active}
              strokeWidth={active ? 2.5 : 2}
            />
            <View style={styles.underlineSlot}>
              {active ? <GradientView style={styles.underline} /> : null}
            </View>
          </Tap>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  bar: {
    flexDirection: 'row',
    paddingTop: space.xs,
    borderTopWidth: StyleSheet.hairlineWidth,
  },
  dark: { backgroundColor: colors.bg.media, borderTopColor: colors.bg.media },
  light: { backgroundColor: colors.bg.surface, borderTopColor: colors.border },
  item: {
    flex: 1,
    minHeight: touchTarget,
    alignItems: 'center',
    justifyContent: 'center',
    gap: space.xs,
  },
  underlineSlot: { height: 2, width: 24 },
  underline: { height: 2, borderRadius: 1 },
});
