import type { ReactNode } from 'react';
import { ScrollView } from 'react-native';
import { Stack } from 'expo-router';

import { colors, fonts, fontSize } from '@/theme';

/**
 * The stack inside a tab that has a header: the native tab bar has no header of its own, so
 * each of these tabs is a stack of one screen, with our header colours and font, and a large
 * title that shrinks on scroll when the page is a scroll view (iOS shrinks it by tracking the
 * screen's first scroll view, so `contentInsetAdjustmentBehavior="automatic"` goes on it).
 *
 * `large={false}` is for a screen that is not a scroll view (a search bar above a grid, a
 * pager): iOS lays a large-title page out from the top of the screen and only insets a scroll
 * view for it, so everything above the list would sit under the title. A plain header keeps
 * the page below it.
 */
export function TabStack({
  title,
  large = true,
  header = true,
}: {
  title: string;
  large?: boolean;
  /** `false` when the page draws its own title (Explore: a title and a search field that stay). */
  header?: boolean;
}) {
  return (
    <Stack
      screenOptions={{
        // The title is large and shrinks as the page scrolls (iOS; Android keeps its header).
        headerShown: header,
        headerLargeTitle: large,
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

/**
 * A tab's page that is not a list (a skeleton, an error, the invitation to join): iOS lays a
 * large-title page out from the top of the screen and only insets a scroll view, so it would sit
 * under the title. This is that scroll view, still, with nothing to scroll.
 */
export function UnderTitle({ children }: { children: ReactNode }) {
  return (
    <ScrollView
      contentInsetAdjustmentBehavior="automatic"
      contentContainerStyle={{ flexGrow: 1 }}
      alwaysBounceVertical={false}
      keyboardShouldPersistTaps="handled"
    >
      {children}
    </ScrollView>
  );
}
