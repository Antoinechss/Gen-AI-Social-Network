import { act, fireEvent, render, screen } from '@testing-library/react-native';

import { ZoomableImage } from '@/components/spawn/ZoomableImage';

type Touch = { identifier: number; pageX: number; pageY: number };

let clock = 0;

/** A responder event the way React Native builds it: the touches, and their history. */
function event(touches: Touch[]) {
  // Each event is a moment later: React Native skips a move it has already counted.
  clock += 1;
  const touchBank = touches.map((t) => ({
    touchActive: true,
    startPageX: t.pageX,
    startPageY: t.pageY,
    startTimeStamp: 0,
    currentPageX: t.pageX,
    currentPageY: t.pageY,
    currentTimeStamp: clock,
    previousPageX: t.pageX,
    previousPageY: t.pageY,
    previousTimeStamp: 0,
  }));
  return {
    nativeEvent: { touches, changedTouches: touches, identifier: 0, timestamp: clock },
    touchHistory: {
      indexOfSingleActiveTouch: touches.length === 1 ? 0 : -1,
      mostRecentTimeStamp: clock,
      numberActiveTouches: touches.length,
      touchBank,
    },
  };
}

const pair = (gap: number): Touch[] => [
  { identifier: 0, pageX: 100 - gap / 2, pageY: 100 },
  { identifier: 1, pageX: 100 + gap / 2, pageY: 100 },
];

/**
 * Calls the frame's responder handler straight away: the test library treats a view whose
 * `onStartShouldSetResponder` says no (to its own probe, with no touches) as not touchable.
 */
async function send(
  frame: ReturnType<typeof screen.getByTestId>,
  name: string,
  e: ReturnType<typeof event>,
) {
  await act(async () => {
    frame.props[`on${name[0]!.toUpperCase()}${name.slice(1)}`](e);
  });
}

async function mount() {
  const onZoomChange = jest.fn();
  await render(
    <ZoomableImage
      uri="http://127.0.0.1:4011/a.jpg"
      label="Look 1"
      active
      onZoomChange={onZoomChange}
    />,
  );
  const image = screen.getByTestId('zoom-image-Look 1');
  const frame = image.parent!;
  await fireEvent(frame, 'layout', { nativeEvent: { layout: { width: 300, height: 400 } } });
  return { onZoomChange, frame, image };
}

describe('ZoomableImage', () => {
  it('shows the picture whole, with its label, until it is pinched', async () => {
    const { onZoomChange } = await mount();
    expect(screen.getByLabelText('Look 1')).toBeTruthy();
    expect(onZoomChange).not.toHaveBeenCalled();
  });

  it('tells the pager when a pinch zooms the picture, and when it is whole again', async () => {
    const { onZoomChange, frame } = await mount();
    expect(frame.props.onStartShouldSetResponder(event(pair(50)))).toBe(true);
    await send(frame, 'responderGrant', event(pair(50)));
    await send(frame, 'responderMove', event(pair(50)));
    await send(frame, 'responderMove', event(pair(150)));
    expect(onZoomChange).toHaveBeenLastCalledWith(true);
    // Pinching back in and letting go snaps it whole.
    await send(frame, 'responderMove', event(pair(50)));
    await send(frame, 'responderRelease', event([]));
    expect(onZoomChange).toHaveBeenLastCalledWith(false);
  });

  it('leaves one finger to the pager while the picture is whole', async () => {
    const { frame } = await mount();
    expect(frame.props.onStartShouldSetResponder(event([pair(0)[0]!]))).toBe(false);
  });
});
