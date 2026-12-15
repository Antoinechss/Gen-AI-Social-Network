import { create } from 'zustand';

import type { Post } from '@/api/types';

interface PreviewState {
  post: Post | null;
  /** A tile was held: show its post. */
  open: (post: Post) => void;
  /** The finger lifted (or the touch was taken over by a scroll). */
  close: () => void;
}

/** The post shown while a grid tile is held down; `PostPreview` (over every screen) draws it. */
export const usePreview = create<PreviewState>()((set) => ({
  post: null,
  open: (post) => set({ post }),
  close: () => set((state) => (state.post ? { post: null } : state)),
}));

/** How long a tile is held before its post shows. */
export const HOLD_MS = 350;

/** Width over height of a post's media ("9:16" is 0.5625); a portrait if it can't be read. */
export function ratioOf(aspect: string): number {
  const [w, h] = aspect.split(':').map(Number);
  return w && h && w > 0 && h > 0 ? w / h : 0.8;
}
