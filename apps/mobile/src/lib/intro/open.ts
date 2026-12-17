import { router } from 'expo-router';

type Measurable = {
  measureInWindow?: (done: (x: number, y: number, width: number, height: number) => void) => void;
};

/**
 * Opens a genial's intro full screen. Where its picture is on screen goes with it, so the intro
 * can grow from there; without it (reduced motion, or nothing to measure) the screen fades in.
 */
export function openIntro(
  picture: unknown,
  { handle, from }: { handle: string; from: 'profile' | 'genial' },
  reduceMotion: boolean,
): void {
  const go = (rect?: Record<'x' | 'y' | 'width' | 'height', string>) =>
    router.push({ pathname: '/intro/[handle]', params: { handle, from, ...rect } });
  const target = picture as Measurable | null | undefined;
  if (reduceMotion || typeof target?.measureInWindow !== 'function') {
    go();
    return;
  }
  target.measureInWindow((x, y, width, height) => {
    if (width > 0 && height > 0) {
      go({ x: `${x}`, y: `${y}`, width: `${width}`, height: `${height}` });
    } else go();
  });
}
