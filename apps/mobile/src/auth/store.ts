import { create } from 'zustand';

import type { GatedAction } from './gating';
import type { StoredSession } from './tokenStorage';

export type AuthStatus = 'loading' | 'ready' | 'error';

export interface AuthState {
  status: AuthStatus;
  session: StoredSession | null;
  /** Action that triggered the sign-in prompt, or null when it is hidden. */
  signInPrompt: GatedAction | null;
  setStatus: (status: AuthStatus) => void;
  setSession: (session: StoredSession | null) => void;
  promptSignIn: (action: GatedAction) => void;
  dismissSignInPrompt: () => void;
}

/**
 * In-memory auth state. Persistence (expo-secure-store) and API calls live in
 * auth/session.ts so this store stays trivial to reset in tests.
 */
export const useAuthStore = create<AuthState>()((set) => ({
  status: 'loading',
  session: null,
  signInPrompt: null,
  setStatus: (status) => set({ status }),
  setSession: (session) => set({ session }),
  promptSignIn: (action) => set({ signInPrompt: action }),
  dismissSignInPrompt: () => set({ signInPrompt: null }),
}));

/** Who is using the app, as a string that changes when they sign in or out; null before a session. */
export const selectIdentity = (s: AuthState) =>
  s.session ? (s.session.kind === 'user' ? `user:${s.session.user.id}` : 'anonymous') : null;
export const selectKind = (s: AuthState) => s.session?.kind ?? null;
export const selectUser = (s: AuthState) => (s.session?.kind === 'user' ? s.session.user : null);
