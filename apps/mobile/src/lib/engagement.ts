import { create } from 'zustand';

/**
 * "Your like counts": a post the person just liked, saved or commented on, waiting for its
 * score chip to give a small burst. The chip takes it once it is on screen (a comment is sent
 * from the sheet over the post, so the burst waits for the sheet to close). No number moves:
 * the score changes on the server, once an hour.
 */
interface EngagementState {
  /** Post ids, each with when it was engaged with. */
  pending: Record<string, number>;
  mark: (postId: string) => void;
  /** Whether `postId` was waiting for its burst; it no longer is. */
  take: (postId: string) => boolean;
}

/** A burst nobody saw within this long is dropped: the moment has passed. */
export const ENGAGED_FOR_MS = 2 * 60_000;

export const useEngagement = create<EngagementState>((set, get) => ({
  pending: {},
  mark: (postId) => set((state) => ({ pending: { ...state.pending, [postId]: Date.now() } })),
  take: (postId) => {
    const at = get().pending[postId];
    if (at === undefined) return false;
    set((state) => {
      const { [postId]: _taken, ...rest } = state.pending;
      return { pending: rest };
    });
    return Date.now() - at < ENGAGED_FOR_MS;
  },
}));

export const markEngaged = (postId: string) => useEngagement.getState().mark(postId);
