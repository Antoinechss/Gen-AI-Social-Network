import { useEffect } from 'react';
import { DynamicColorIOS, Platform } from 'react-native';
import { NativeTabs } from 'expo-router/native-tabs';

import { useMyGenials, useOwnedGenials } from '@/lib/spawn/myGenials';
import { colors } from '@/theme';

/** The icons are drawn from our own (scripts/tab-icons.mjs): one line, one filled when selected. */
const ICONS = {
  index: {
    default: require('../../../assets/tabs/home.png'),
    selected: require('../../../assets/tabs/home-selected.png'),
  },
  explore: {
    default: require('../../../assets/tabs/explore.png'),
    selected: require('../../../assets/tabs/explore-selected.png'),
  },
  genial: {
    default: require('../../../assets/tabs/genial.png'),
    selected: require('../../../assets/tabs/genial-selected.png'),
  },
  activity: {
    default: require('../../../assets/tabs/activity.png'),
    selected: require('../../../assets/tabs/activity-selected.png'),
  },
  me: {
    default: require('../../../assets/tabs/user.png'),
    selected: require('../../../assets/tabs/user-selected.png'),
  },
} as const;

const TABS = [
  { name: 'index', label: 'Home' },
  { name: 'explore', label: 'Explore' },
  { name: 'genial', label: 'My genials' },
  { name: 'activity', label: 'Activity' },
  { name: 'me', label: 'My account' },
] as const;

/**
 * The glass bar of iOS 26 turns dark over dark content (a black feed, a night video), and a
 * fixed ink icon vanishes on it. A colour per appearance follows the glass; the rest of the app
 * stays light (`userInterfaceStyle`), and older bars and Android keep the light one.
 */
const followsBar = (light: string, dark: string) =>
  Platform.OS === 'ios' ? DynamicColorIOS({ light, dark }) : light;

const SELECTED = followsBar(colors.text.primary, colors.text.onMedia);
const IDLE = followsBar(colors.text.secondary, colors.text.onMediaMuted);

/**
 * The system's own tab bar (liquid glass on iOS 26, the platform's own on older iPhones and
 * Android), with our icons, icons only. On iOS 26 it floats over the feed and shrinks as the
 * feed scrolls down. The My genials tab is only there for who spawned a genial.
 */
export default function TabsLayout() {
  const hydrate = useMyGenials((s) => s.hydrate);
  useEffect(() => void hydrate(), [hydrate]);
  const owns = useOwnedGenials().length > 0;
  return (
    <NativeTabs
      tintColor={SELECTED}
      iconColor={{ default: IDLE, selected: SELECTED }}
      minimizeBehavior="onScrollDown"
    >
      {TABS.map(({ name, label }) => (
        <NativeTabs.Trigger key={name} name={name} hidden={name === 'genial' && !owns}>
          <NativeTabs.Trigger.Icon src={ICONS[name]} renderingMode="template" />
          <NativeTabs.Trigger.Label hidden>{label}</NativeTabs.Trigger.Label>
        </NativeTabs.Trigger>
      ))}
    </NativeTabs>
  );
}
