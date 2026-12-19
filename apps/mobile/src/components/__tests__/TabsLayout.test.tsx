import { DynamicColorIOS, Platform } from 'react-native';
import { render, renderHook, screen } from '@testing-library/react-native';

import TabsLayout from '@/app/(tabs)/_layout';
import { useTabBarClearance } from '@/lib/useTabBarClearance';
import { colors } from '@/theme';

let tabsProps: Record<string, unknown> = {};
jest.mock('expo-router/native-tabs', () => {
  const { View } = jest.requireActual<typeof import('react-native')>('react-native');
  const Trigger = Object.assign(
    ({ name, children }: { name: string; children: React.ReactNode }) => (
      <View testID={`tab-${name}`}>{children}</View>
    ),
    {
      Icon: ({ src }: { src: unknown }) => (
        <View testID="tab-icon" accessibilityValue={{ text: JSON.stringify(src !== undefined) }} />
      ),
      Label: ({ children, hidden }: { children: string; hidden?: boolean }) => (
        <View
          testID="tab-label"
          accessibilityLabel={children}
          accessibilityState={{ disabled: hidden }}
        />
      ),
    },
  );
  return {
    NativeTabs: Object.assign(
      (props: Record<string, unknown> & { children: React.ReactNode }) => {
        tabsProps = props;
        return props.children;
      },
      { Trigger },
    ),
  };
});
jest.mock('@/lib/spawn/myGenials', () => ({
  useMyGenials: () => jest.fn(),
  useOwnedGenials: () => [],
}));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 34, left: 0, right: 0 }),
}));

describe('the tab bar', () => {
  it('is the system’s, with the five tabs in order, icons only', async () => {
    await render(<TabsLayout />);
    const tabs = screen.getAllByTestId(/^tab-(index|explore|genial|activity|me)$/);
    expect(tabs.map((tab) => tab.props.testID)).toEqual([
      'tab-index',
      'tab-explore',
      'tab-genial',
      'tab-activity',
      'tab-me',
    ]);
    expect(screen.getAllByTestId('tab-icon')).toHaveLength(5);
    // The names are kept for screen readers; only their display is turned off.
    const labels = screen.getAllByTestId('tab-label');
    expect(labels.map((label) => label.props.accessibilityLabel)).toEqual([
      'Home',
      'Explore',
      'My genials',
      'Activity',
      'My account',
    ]);
    expect(labels.every((label) => label.props.accessibilityState.disabled)).toBe(true);
  });

  it('turns its icons light when the glass turns dark over a black screen', async () => {
    await render(<TabsLayout />);
    const selected = DynamicColorIOS({ light: colors.text.primary, dark: colors.text.onMedia });
    const idle = DynamicColorIOS({ light: colors.text.secondary, dark: colors.text.onMediaMuted });
    expect(tabsProps.tintColor).toEqual(selected);
    expect(tabsProps.iconColor).toEqual({ default: idle, selected });
  });

  it('shrinks on scroll down where iOS 26 does it', async () => {
    await render(<TabsLayout />);
    expect(tabsProps.minimizeBehavior).toBe('onScrollDown');
  });
});

describe('room left for the tab bar', () => {
  const original = Platform.Version;
  afterEach(() => {
    Platform.OS = 'ios';
    Object.defineProperty(Platform, 'Version', { value: original, configurable: true });
  });

  it('is the floating bar plus the home indicator on iOS 26', async () => {
    Platform.OS = 'ios';
    Object.defineProperty(Platform, 'Version', { value: '26.0', configurable: true });
    const { result } = await renderHook(() => useTabBarClearance());
    expect(result.current).toBe(34 + 32);
  });

  it('is nothing where the bar takes its own room (older iPhones, Android)', async () => {
    Platform.OS = 'ios';
    Object.defineProperty(Platform, 'Version', { value: '18.4', configurable: true });
    expect((await renderHook(() => useTabBarClearance())).result.current).toBe(0);
    Platform.OS = 'android';
    Object.defineProperty(Platform, 'Version', { value: 35, configurable: true });
    expect((await renderHook(() => useTabBarClearance())).result.current).toBe(0);
  });
});
