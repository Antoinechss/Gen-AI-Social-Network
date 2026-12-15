import { useCallback, useEffect, useRef } from 'react';
import type { GestureResponderEvent } from 'react-native';

/** How long a tap waits for a second one. */
export const DOUBLE_TAP_MS = 280;

/**
 * One handler for a single tap and a double tap on the same thing, the way Instagram does it:
 * a second tap within `DOUBLE_TAP_MS` is the double tap (and the first one does nothing); a
 * tap that stays alone becomes the single tap once that time has passed. With no
 * `onDoubleTap`, a tap is a tap straight away, with no waiting.
 */
export function useTaps({
  onTap,
  onDoubleTap,
}: {
  onTap?: () => void;
  onDoubleTap?: (x: number, y: number) => void;
}) {
  const waiting = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(
    () => () => {
      if (waiting.current) clearTimeout(waiting.current);
    },
    [],
  );

  return useCallback(
    (event: GestureResponderEvent) => {
      if (!onDoubleTap) {
        onTap?.();
        return;
      }
      if (waiting.current) {
        clearTimeout(waiting.current);
        waiting.current = null;
        // Where the second finger landed, in the pressed view's own coordinates.
        const { locationX, locationY } = event?.nativeEvent ?? { locationX: 0, locationY: 0 };
        onDoubleTap(locationX, locationY);
        return;
      }
      waiting.current = setTimeout(() => {
        waiting.current = null;
        onTap?.();
      }, DOUBLE_TAP_MS);
    },
    [onTap, onDoubleTap],
  );
}
