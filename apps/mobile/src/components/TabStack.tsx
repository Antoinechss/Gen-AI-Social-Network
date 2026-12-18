import { Stack } from 'expo-router';

import { colors, fonts, fontSize } from '@/theme';

/**
 * The stack inside a tab that has a header: the native tab bar has no header of its own, so
 * each of these tabs is a stack of one screen, with our header colours and font, and a large
 * title that shrinks on scroll when the page is a scroll view (iOS shrinks it by tracking the
 * screen's first scroll view, so `contentInsetAdjustmentBehavior="automatic"` goes on it).
 */
export function TabStack({ title }: { title: string }) {
  return (
    <Stack
      screenOptions={{
        // The title is large and shrinks as the page scrolls (iOS; Android keeps its header).
        headerLargeTitle: true,
        headerLargeTitleShadowVisible: false,
        headerLargeStyle: { backgroundColor: colors.bg.base },
        headerLargeTitleStyle: { fontFamily: fonts.extraBold, color: colors.text.primary },
        headerShadowVisible: false,
        headerStyle: { backgroundColor: colors.bg.base },
        headerTitleStyle: {
          fontFamily: fonts.extraBold,
          fontSize: fontSize.lg,
          color: colors.text.primary,
        },
        contentStyle: { backgroundColor: colors.bg.base },
      }}
    >
      <Stack.Screen name="index" options={{ title }} />
    </Stack>
  );
}
