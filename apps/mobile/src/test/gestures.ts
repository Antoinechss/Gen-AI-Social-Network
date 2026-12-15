import { act, type screen } from '@testing-library/react-native';

/**
 * Responder events the way React Native builds them, for driving a PanResponder in a test.
 */

export type Touch = { identifier: number; pageX: number; pageY: number };

let clock = 0;

/** A responder event the way React Native builds it: the touches, and their history. */
export function event(
  touches: Touch[],
  { before, ms = 1, down = true }: { before?: Touch[]; ms?: number; down?: boolean } = {},
) {
  // Each event is a moment later: React Native skips a move it has already counted.
  const earlier = clock;
  clock += ms;
  const touchBank = touches.map((t, i) => ({
    touchActive: down,
    startPageX: before?.[i]?.pageX ?? t.pageX,
    startPageY: before?.[i]?.pageY ?? t.pageY,
    startTimeStamp: 0,
    currentPageX: t.pageX,
    currentPageY: t.pageY,
    currentTimeStamp: clock,
    previousPageX: before?.[i]?.pageX ?? t.pageX,
    previousPageY: before?.[i]?.pageY ?? t.pageY,
    previousTimeStamp: earlier,
  }));
  return {
    persist: () => undefined,
    nativeEvent: { touches, changedTouches: touches, identifier: 0, timestamp: clock },
    touchHistory: {
      indexOfSingleActiveTouch: touches.length === 1 ? 0 : -1,
      mostRecentTimeStamp: clock,
      numberActiveTouches: touches.length,
      touchBank,
    },
  };
}

export const pair = (gap: number): Touch[] => [
  { identifier: 0, pageX: 100 - gap / 2, pageY: 100 },
  { identifier: 1, pageX: 100 + gap / 2, pageY: 100 },
];

/**
 * Calls the frame's responder handler straight away: the test library treats a view whose
 * `onStartShouldSetResponder` says no (to its own probe, with no touches) as not touchable.
 */
export async function send(
  frame: ReturnType<typeof screen.getByTestId>,
  name: string,
  e: ReturnType<typeof event>,
) {
  await act(async () => {
    frame.props[`on${name[0]!.toUpperCase()}${name.slice(1)}`](e);
  });
}

/** One finger at height `y`. */
export const one = (y: number): Touch[] => [{ identifier: 0, pageX: 100, pageY: y }];
