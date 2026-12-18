import { create } from 'zustand';

import type { ConfirmAction } from './confirmPrompt';
import type { GatedAction } from './gating';
import type { AccountEntry, StoredSession } from './tokenStorage';

export type AuthStatus = 'loading' | 'ready' | 'error';

export interface AuthState {
  status: AuthStatus;
  session: StoredSession | null;
  /** The accounts kept on this phone (not their tokens), most recently used first. */
  accounts: AccountEntry[];
  /** What a new, unconfirmed account tried, until the sheet that says so is shown. */
  confirmPrompt: ConfirmAction | null;
  /** The accounts whose "confirm your email" reminder was put away, until the app is closed. */
  dismissedReminders: string[];
  /** Action that triggered the sign-in prompt, or null when it is hidden. */
  signInPrompt: GatedAction | null;
  setStatus: (status: AuthStatus) => void;
  setSession: (session: StoredSession | null) => void;
  setAccounts: (accounts: AccountEntry[]) => void;
  promptSignIn: (action: GatedAction) => void;
  dismissSignInPrompt: () => void;
  promptConfirm: (action: ConfirmAction) => void;
  dismissConfirmPrompt: () => void;
  dismissReminder: (userId: string) => void;
}

/**
 * In-memory auth state. Persistence (expo-secure-store) and API calls live in
 * auth/session.ts so this store stays trivial to reset in tests.
 */
export const useAuthStore = create<AuthState>()((set) => ({
  status: 'loading',
  session: null,
  accounts: [],
  signInPrompt: null,
  confirmPrompt: null,
  dismissedReminders: [],
  setStatus: (status) => set({ status }),
  setSession: (session) => set({ session }),
  setAccounts: (accounts) => set({ accounts }),
  promptSignIn: (action) => set({ signInPrompt: action }),
  dismissSignInPrompt: () => set({ signInPrompt: null }),
  promptConfirm: (action) => set({ confirmPrompt: action }),
  dismissConfirmPrompt: () => set({ confirmPrompt: null }),
  dismissReminder: (userId) =>
    set((s) => ({ dismissedReminders: [...s.dismissedReminders, userId] })),
}));

/** Who is using the app, as a string that changes when they sign in or out; null before a session. */
export const selectIdentity = (s: AuthState) =>
  s.session ? (s.session.kind === 'user' ? `user:${s.session.user.id}` : 'anonymous') : null;
export const selectKind = (s: AuthState) => s.session?.kind ?? null;
export const selectUser = (s: AuthState) => (s.session?.kind === 'user' ? s.session.user : null);
export const selectAccounts = (s: AuthState) => s.accounts;
