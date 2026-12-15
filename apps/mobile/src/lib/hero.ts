import type { GestureResponderEvent } from 'react-native';
import { create } from 'zustand';

/** Where a picture was on screen, and what it was: the start of a grow-to-full-screen. */
export interface Hero {
  /** A new one for each start, so a second hero restarts the animation. */
  key: number;
  uri: string;
  x: number;
  y: number;
  width: number;
  height: number;
}

interface HeroState {
  hero: Hero | null;
  start: (from: Omit<Hero, 'key'>) => void;
  clear: () => void;
}

let next = 0;

/**
 * The thumbnail that is growing into the post it opens. A grid tile starts it just before it
 * navigates; `HeroOverlay` (above the screens) plays it and clears it. Real shared-element
 * transitions need a native build (a Reanimated static flag), which Expo Go doesn't have.
 */
export const useHero = create<HeroState>()((set) => ({
  hero: null,
  start: (from) => set({ hero: { ...from, key: ++next } }),
  clear: () => set({ hero: null }),
}));

type Measurable = {
  measureInWindow?: (done: (x: number, y: number, width: number, height: number) => void) => void;
};

/**
 * Opens something from a picture that was tapped: where the picture is on screen is measured,
 * the hero starts from there, then `go` navigates. Straight to `go` when motion is reduced or the
 * picture can't be measured.
 */
export function openFrom(
  event: GestureResponderEvent | undefined,
  uri: string,
  go: () => void,
  reduceMotion: boolean,
): void {
  const target = event?.currentTarget as unknown as Measurable | undefined;
  if (reduceMotion || typeof target?.measureInWindow !== 'function') {
    go();
    return;
  }
  target.measureInWindow((x, y, width, height) => {
    if (width > 0 && height > 0) useHero.getState().start({ uri, x, y, width, height });
    go();
  });
}
