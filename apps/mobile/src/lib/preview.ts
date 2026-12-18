import { create } from 'zustand';

import type { Post } from '@/api/types';

interface PreviewState {
  post: Post | null;
  /** The menu is open: the post stays on screen until it is closed. */
  pinned: boolean;
  /** A tile was held: show its post. */
  open: (post: Post) => void;
  /** The finger lifted (or the touch was taken over by a scroll). Nothing while pinned. */
  close: () => void;
  /** Keeps the post shown while a menu is over it. */
  pin: () => void;
  /** The menu went away: the post goes with it. */
  release: () => void;
}

/** The post shown while a grid tile is held down; `PostPreview` (over every screen) draws it. */
export const usePreview = create<PreviewState>()((set) => ({
  post: null,
  pinned: false,
  open: (post) => set({ post }),
  close: () => set((state) => (state.post && !state.pinned ? { post: null } : state)),
  pin: () => set({ pinned: true }),
  release: () => set({ pinned: false, post: null }),
}));

/** How long a tile is held before its post shows. */
export const HOLD_MS = 350;

/** How much longer the tile is held before the menu comes up under the post. */
export const MENU_MS = 450;

/** Width over height of a post's media ("9:16" is 0.5625); a portrait if it can't be read. */
export function ratioOf(aspect: string): number {
  const [w, h] = aspect.split(':').map(Number);
  return w && h && w > 0 && h > 0 ? w / h : 0.8;
}
