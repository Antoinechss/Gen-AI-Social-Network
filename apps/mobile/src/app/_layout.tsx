import { useEffect, useRef, useState } from 'react';
import { QueryClientProvider } from '@tanstack/react-query';
import { router, SplashScreen, Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

import { createQueryClient } from '@/api/queryClient';
import { bootstrapSession } from '@/auth/session';
import { useAuthStore } from '@/auth/store';
import { useViewQueueFlushing } from '@/views/appViewQueue';

// Keep the splash screen up until the session is restored or created.
void SplashScreen.preventAutoHideAsync();

export default function RootLayout() {
  const [queryClient] = useState(createQueryClient);
  const status = useAuthStore((s) => s.status);

  useEffect(() => {
    void bootstrapSession();
  }, []);
  useViewQueueFlushing();
  useEffect(() => {
    if (status !== 'loading') void SplashScreen.hideAsync();
  }, [status]);

  // Viewer state (likes, saves, follows) depends on who is signed in: refetch on change.
  const identity = useAuthStore((s) =>
    s.session ? (s.session.kind === 'user' ? `user:${s.session.user.id}` : 'anonymous') : null,
  );
  // Compare with the last known identity: first launch (none -> anonymous) needs no
  // reset, and sign-out passes through "no session" before the new anonymous one.
  const lastIdentity = useRef<string | null>(null);
  useEffect(() => {
    if (identity === null) return;
    if (lastIdentity.current !== null && lastIdentity.current !== identity) {
      void queryClient.resetQueries();
    }
    lastIdentity.current = identity;
  }, [identity, queryClient]);

  return (
    <QueryClientProvider client={queryClient}>
      <StatusBar style="auto" />
      <SignInPromptHost />
      <Stack>
        <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
        <Stack.Screen name="agents/[handle]" options={{ title: 'Agent' }} />
        <Stack.Screen
          name="posts/[postId]/index"
          options={{ title: '', headerTransparent: true, headerTintColor: '#fff' }}
        />
        <Stack.Screen
          name="posts/[postId]/comments"
          options={{
            title: 'Comments',
            presentation: 'formSheet',
            sheetAllowedDetents: [0.75, 1],
            sheetGrabberVisible: true,
          }}
        />
        <Stack.Screen
          name="report"
          options={{ title: 'Report', presentation: 'formSheet', sheetAllowedDetents: [0.75] }}
        />
        <Stack.Screen
          name="sign-in-prompt"
          options={{
            headerShown: false,
            presentation: 'formSheet',
            sheetAllowedDetents: 'fitToContents',
            sheetGrabberVisible: true,
          }}
        />
        <Stack.Screen name="auth" options={{ title: 'Account', presentation: 'modal' }} />
        <Stack.Screen name="me/saved" options={{ title: 'Saved' }} />
        <Stack.Screen name="me/liked" options={{ title: 'Liked' }} />
        <Stack.Screen name="me/following" options={{ title: 'Following' }} />
        <Stack.Screen name="me/blocks" options={{ title: 'Blocked users' }} />
      </Stack>
    </QueryClientProvider>
  );
}

/**
 * Turns `promptSignIn(action)` from anywhere (including mutations' onError) into a
 * navigation to the prompt sheet, which also shows above other sheets.
 */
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
