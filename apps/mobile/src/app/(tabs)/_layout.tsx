import { useEffect } from 'react';
import { Tabs } from 'expo-router/js-tabs';

import { BottomNav } from '@/components/brand/BottomNav';
import { useMyGenials } from '@/lib/spawn/myGenials';
import { colors, fonts, fontSize } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

export default function TabsLayout() {
  const hydrate = useMyGenials((s) => s.hydrate);
  useEffect(() => void hydrate(), [hydrate]);
  // Tabs cross-fade rather than cut; with reduced motion they cut.
  const reduceMotion = usePrefersReducedMotion();
  return (
    <Tabs
      tabBar={(props) => <BottomNav {...props} />}
      screenOptions={{
        animation: reduceMotion ? 'none' : 'fade',
        headerStyle: { backgroundColor: colors.bg.base },
        headerShadowVisible: false,
        headerTitleStyle: {
          fontFamily: fonts.extraBold,
          fontSize: fontSize.lg,
          color: colors.text.primary,
        },
        sceneStyle: { backgroundColor: colors.bg.base },
      }}
    >
      <Tabs.Screen name="index" options={{ title: 'Home', headerShown: false }} />
      <Tabs.Screen name="explore" options={{ title: 'Explore' }} />
      <Tabs.Screen name="genial" options={{ title: 'My genials' }} />
      <Tabs.Screen name="activity" options={{ title: 'Activity' }} />
      <Tabs.Screen name="me" options={{ title: 'My account' }} />
    </Tabs>
  );
}
