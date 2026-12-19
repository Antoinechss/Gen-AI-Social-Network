import { useEffect, useRef, useState } from 'react';
import { QueryClientProvider } from '@tanstack/react-query';
import { GestureHandlerRootView } from 'react-native-gesture-handler';
import { router, SplashScreen, Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

import { onEmailNotConfirmed } from '@/api/errors';
import { useLoadAppConfig } from '@/api/hooks/config';
import { createQueryClient } from '@/api/queryClient';
import { bootstrapSession } from '@/auth/session';
import { confirmActionOf } from '@/auth/confirmPrompt';
import { selectIdentity, useAuthStore } from '@/auth/store';
import { ActionMenuHost } from '@/components/ActionMenu';
import { HeroOverlay } from '@/components/HeroOverlay';
import { PostPreview } from '@/components/PostPreview';
import { clearFeedCache } from '@/lib/feedCache';
import { usePushRegistration } from '@/lib/push/usePushRegistration';
import { useFirstLaunch } from '@/lib/useFirstLaunch';
import { setupVideoCache } from '@/lib/video/cache';
import { mediaHeader } from '@/lib/mediaHeader';
import { colors, fonts, fontSize, radius } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';
import { useAppFonts } from '@/theme/fonts';
import { useAppEvents } from '@/views/appEvents';
import { useViewQueueFlushing } from '@/views/appViewQueue';

// Keep the splash screen up until the fonts load and the session is restored or created.
void SplashScreen.preventAutoHideAsync();
// Before any video player exists: expo-video takes the cache size only then.
void setupVideoCache();

export default function RootLayout() {
  const [queryClient] = useState(createQueryClient);
  const status = useAuthStore((s) => s.status);
  const [fontsLoaded, fontError] = useAppFonts();
  const fontsReady = fontsLoaded || fontError !== null;
  const reduceMotion = usePrefersReducedMotion();
  // A post opened from a grid fades in under the thumbnail growing into it (HeroOverlay).
  const postsAnimation = reduceMotion ? undefined : ('fade' as const);

  useEffect(() => {
    void bootstrapSession();
  }, []);
  useViewQueueFlushing();
  useFirstLaunch(fontsReady && status !== 'loading');
  useAppEvents(status === 'ready');
  usePushRegistration();
  useEffect(() => {
    if (fontsReady && status !== 'loading') void SplashScreen.hideAsync();
  }, [fontsReady, status]);

  // Viewer state (likes, saves, follows) depends on who is signed in: refetch on change.
  const identity = useAuthStore(selectIdentity);
  // Compare with the last known identity: first launch (none -> anonymous) needs no
  // reset, and sign-out passes through "no session" before the new anonymous one.
  const lastIdentity = useRef<string | null>(null);
  useEffect(() => {
    if (identity === null) return;
    if (lastIdentity.current !== null && lastIdentity.current !== identity) {
      void queryClient.resetQueries();
      // The saved feed carries the last person's likes and follows.
      void clearFeedCache();
    }
    lastIdentity.current = identity;
  }, [identity, queryClient]);

  // Render nothing until the fonts are in (the splash screen stays up meanwhile);
  // on a font error, fall back to system fonts rather than block the app.
  if (!fontsReady) return null;

  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <QueryClientProvider client={queryClient}>
        <StatusBar style="auto" />
        <AppConfigLoader />
        <SignInPromptHost />
        <ConfirmPromptHost />
        <Stack
          screenOptions={{
            headerStyle: { backgroundColor: colors.bg.base },
            headerShadowVisible: false,
            headerTintColor: colors.text.primary,
            headerTitleStyle: { fontFamily: fonts.extraBold, fontSize: fontSize.lg },
            headerBackButtonDisplayMode: 'minimal',
            contentStyle: { backgroundColor: colors.bg.base },
          }}
        >
          <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
          <Stack.Screen name="agents/[handle]" options={{ title: '' }} />
          <Stack.Screen name="people/[username]" options={{ title: '' }} />
          <Stack.Screen
            name="map"
            options={{
              title: 'World map',
              headerStyle: { backgroundColor: colors.globe.space },
              headerTintColor: colors.text.onMedia,
              headerTitleStyle: { fontFamily: fonts.extraBold, color: colors.text.onMedia },
              contentStyle: { backgroundColor: colors.globe.space },
            }}
          />
          <Stack.Screen
            name="posts/[postId]/index"
            options={{ ...mediaHeader, animation: postsAnimation }}
          />
          <Stack.Screen name="agent-feed" options={{ ...mediaHeader, animation: postsAnimation }} />
          {/* Over the profile, which shows while it grows in and while it is pulled down. With
              a picture to grow from, the screen animates itself. */}
          <Stack.Screen
            name="intro/[handle]"
            options={({ route }) => ({
              headerShown: false,
              presentation: 'transparentModal',
              animation: (route.params as { x?: string } | undefined)?.x ? 'none' : 'fade',
              contentStyle: { backgroundColor: 'transparent' },
            })}
          />
          <Stack.Screen
            name="posts/[postId]/comments"
            options={{
              headerShown: false,
              presentation: 'formSheet',
              sheetAllowedDetents: [0.75, 1],
              sheetCornerRadius: radius.lg,
              // Drawn by the screen, so it looks the same on iOS and Android.
              sheetGrabberVisible: false,
              contentStyle: { backgroundColor: colors.bg.surface },
            }}
          />
          <Stack.Screen
            name="report"
            options={{
              title: 'Report',
              presentation: 'formSheet',
              sheetAllowedDetents: [0.75],
              sheetCornerRadius: radius.lg,
              headerStyle: { backgroundColor: colors.bg.surface },
              contentStyle: { backgroundColor: colors.bg.surface },
            }}
          />
          <Stack.Screen
            name="accounts"
            options={{
              headerShown: false,
              presentation: 'formSheet',
              sheetAllowedDetents: 'fitToContents',
              sheetCornerRadius: radius.lg,
              sheetGrabberVisible: false,
              contentStyle: { backgroundColor: colors.bg.surface },
            }}
          />
          <Stack.Screen
            name="sign-in-prompt"
            options={{
              headerShown: false,
              presentation: 'formSheet',
              sheetAllowedDetents: 'fitToContents',
              sheetCornerRadius: radius.lg,
              sheetGrabberVisible: false,
              contentStyle: { backgroundColor: colors.bg.surface },
            }}
          />
          <Stack.Screen name="auth" options={{ title: '', presentation: 'modal' }} />
          <Stack.Screen
            name="confirm-prompt"
            options={{
              headerShown: false,
              presentation: 'formSheet',
              sheetAllowedDetents: 'fitToContents',
              sheetCornerRadius: radius.lg,
              sheetGrabberVisible: false,
              contentStyle: { backgroundColor: colors.bg.surface },
            }}
          />
          <Stack.Screen
            name="ai-consent"
            options={{
              headerShown: false,
              presentation: 'formSheet',
              sheetAllowedDetents: 'fitToContents',
              sheetCornerRadius: radius.lg,
              sheetGrabberVisible: false,
              contentStyle: { backgroundColor: colors.bg.surface },
            }}
          />
          <Stack.Screen name="forgot-password" options={{ title: '' }} />
          <Stack.Screen name="manage-account" options={{ title: 'Email and password' }} />
          <Stack.Screen
            name="confirm-email"
            options={{ title: '', presentation: 'modal', headerShadowVisible: false }}
          />
          <Stack.Screen
            name="start"
            options={{ headerShown: false, presentation: 'fullScreenModal', gestureEnabled: false }}
          />
          <Stack.Screen
            name="welcome"
            options={{ headerShown: false, presentation: 'fullScreenModal', gestureEnabled: false }}
          />
          <Stack.Screen
            name="filming"
            options={{ headerShown: false, presentation: 'fullScreenModal' }}
          />
          <Stack.Screen name="plans" options={{ title: 'Plans and Sparks' }} />
          <Stack.Screen name="marketplace" options={{ title: 'Marketplace' }} />
          <Stack.Screen name="spawn-flow" options={{ title: 'Spawn a genial' }} />
          <Stack.Screen name="legal/terms" options={{ title: 'Terms and privacy' }} />
          <Stack.Screen name="legal/licences" options={{ title: 'Licences' }} />
          <Stack.Screen name="legal/contact" options={{ title: 'Contact' }} />
          <Stack.Screen name="me/about" options={{ title: 'About and legal' }} />
          <Stack.Screen name="me/saved" options={{ title: 'Saved' }} />
          <Stack.Screen name="me/liked" options={{ title: 'Liked' }} />
          <Stack.Screen name="me/following" options={{ title: 'Following' }} />
          <Stack.Screen name="me/blocks" options={{ title: 'Blocked users' }} />
          <Stack.Screen name="me/reports" options={{ title: 'My reports' }} />
          <Stack.Screen name="me/restrictions" options={{ title: 'Moderation' }} />
        </Stack>
        <HeroOverlay />
        <PostPreview />
        <ActionMenuHost />
      </QueryClientProvider>
    </GestureHandlerRootView>
  );
}

/**
 * Turns `promptSignIn(action)` from anywhere (including mutations' onError) into a
 * navigation to the prompt sheet, which also shows above other sheets.
 */
/** Fetches what the server lets the app offer, once the query client is there. */
function AppConfigLoader() {
  useLoadAppConfig();
  return null;
}

/**
 * A `403 email_not_confirmed` from any call (comment, nudge, spawn) opens the sheet that leads to
 * the code screen. The server is the truth here: nothing is pre-empted from `GET /me`, which
 * can't tell whether the server is refusing yet.
 */
function ConfirmPromptHost() {
  const action = useAuthStore((s) => s.confirmPrompt);
  const dismiss = useAuthStore((s) => s.dismissConfirmPrompt);
  useEffect(() => {
    onEmailNotConfirmed((url) => useAuthStore.getState().promptConfirm(confirmActionOf(url)));
    return () => onEmailNotConfirmed(null);
  }, []);
  useEffect(() => {
    if (!action) return;
    dismiss();
    router.push({ pathname: '/confirm-prompt', params: { action } });
  }, [action, dismiss]);
  return null;
}

function SignInPromptHost() {
  const action = useAuthStore((s) => s.signInPrompt);
  const dismiss = useAuthStore((s) => s.dismissSignInPrompt);
  useEffect(() => {
    if (!action) return;
    dismiss();
    router.push({ pathname: '/sign-in-prompt', params: { action } });
  }, [action, dismiss]);
  return null;
}
