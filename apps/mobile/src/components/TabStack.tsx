import { Stack } from 'expo-router';

import { colors, fonts, fontSize } from '@/theme';

/**
 * The stack inside a tab that has a header: the native tab bar has no header of its own, so
 * each of these tabs is a stack of one screen, with our header colours and font.
 */
export function TabStack({ title }: { title: string }) {
  return (
    <Stack
      screenOptions={{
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
