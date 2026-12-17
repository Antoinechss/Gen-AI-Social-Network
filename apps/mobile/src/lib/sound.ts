import { create } from 'zustand';

interface Sound {
  muted: boolean;
  toggle: () => void;
}

/**
 * Whether videos play with sound: on until the viewer turns it off. One choice for every video,
 * kept until the app is closed (nothing is saved).
 */
export const useSound = create<Sound>((set) => ({
  muted: false,
  toggle: () => set((state) => ({ muted: !state.muted })),
}));
