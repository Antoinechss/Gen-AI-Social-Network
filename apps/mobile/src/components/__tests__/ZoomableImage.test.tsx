import { useEffect } from 'react';
import { act, render, screen } from '@testing-library/react-native';
import { GestureHandlerRootView, State } from 'react-native-gesture-handler';
import { fireGestureHandler, getByGestureTestId } from 'react-native-gesture-handler/jest-utils';
import { useSharedValue, type SharedValue } from 'react-native-reanimated';

import { ZoomableImage } from '@/components/spawn/ZoomableImage';
import { dimFor } from '@/lib/spawn/pinch';
import { usePrefersReducedMotion } from '@/theme/motion';

jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => false) }));

// The shared value the harness made, for the tests to read.
const held: { drag?: SharedValue<number> } = {};
const drag = {
  get: () => held.drag!.get(),
  set: (value: number) => held.drag!.set(value),
};
function Harness(props: {
  onZoomChange: (zoomed: boolean) => void;
  onDismiss: () => void;
  active?: boolean;
}) {
  const dragged = useSharedValue(0);
  useEffect(() => {
    held.drag = dragged;
  }, [dragged]);
  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <ZoomableImage
        uri="http://127.0.0.1:4011/a.jpg"
        label="Look 1"
        active={props.active ?? true}
        drag={dragged}
        onZoomChange={props.onZoomChange}
        onDismiss={props.onDismiss}
      />
    </GestureHandlerRootView>
  );
}

async function mount(active = true) {
  const onZoomChange = jest.fn();
  const onDismiss = jest.fn();
  await render(<Harness onZoomChange={onZoomChange} onDismiss={onDismiss} active={active} />);
  const frame = screen.getByTestId('zoom-image-Look 1').parent!;
  await act(async () =>
    frame.props.onLayout({ nativeEvent: { layout: { width: 300, height: 400 } } }),
  );
  const gesture = (name: string) => getByGestureTestId(`Look 1:${name}`);
  return { onZoomChange, onDismiss, gesture };
}

// Calls back to the JS side travel in microtasks, which fake timers hold until time passes.
const fire = (target: ReturnType<typeof getByGestureTestId>, events: object[]) =>
  act(async () => {
    fireGestureHandler(target, events as never);
    jest.advanceTimersByTime(0);
  });

beforeEach(() => {
  jest.useFakeTimers();
  jest.mocked(usePrefersReducedMotion).mockReturnValue(false);
});
afterEach(() => jest.useRealTimers());

describe('ZoomableImage', () => {
  it('shows the picture whole, with its label, until it is pinched', async () => {
    const { onZoomChange } = await mount();
    expect(screen.getByLabelText('Look 1')).toBeTruthy();
    expect(onZoomChange).not.toHaveBeenCalled();
  });

  it('tells the pager when a pinch zooms the picture, and when it is whole again', async () => {
    const { onZoomChange, gesture } = await mount();
    await fire(gesture('pinch'), [
      { state: State.BEGAN },
      { state: State.ACTIVE, scale: 1 },
      { state: State.ACTIVE, scale: 2.5 },
    ]);
    expect(onZoomChange).toHaveBeenLastCalledWith(true);

    // Pinching back in and letting go snaps it whole.
    await fire(gesture('pinch'), [
      { state: State.BEGAN },
      { state: State.ACTIVE, scale: 1 },
      { state: State.ACTIVE, scale: 0.3 },
      { state: State.END, scale: 0.3 },
    ]);
    expect(onZoomChange).toHaveBeenLastCalledWith(false);
  });

  it('zooms in on a double tap, and back out on the next', async () => {
    const { onZoomChange, gesture } = await mount();
    await fire(gesture('double-tap'), [{ state: State.ACTIVE, x: 100, y: 100 }]);
    expect(onZoomChange).toHaveBeenLastCalledWith(true);
    await fire(gesture('double-tap'), [{ state: State.ACTIVE, x: 100, y: 100 }]);
    expect(onZoomChange).toHaveBeenLastCalledWith(false);
  });

  it('moves a zoomed picture with one finger, never past its edges', async () => {
    // Zoomed at once, so that the pan has a zoomed picture to move.
    jest.mocked(usePrefersReducedMotion).mockReturnValue(true);
    const { gesture } = await mount();
    await fire(gesture('double-tap'), [{ state: State.ACTIVE, x: 150, y: 200 }]);
    await act(async () => void jest.advanceTimersByTime(600));
    const place = () => screen.getByTestId('zoom-image-Look 1').props.jestAnimatedStyle?.value;
    expect(place().transform).toEqual(expect.arrayContaining([{ scale: 2.5 }]));

    await fire(gesture('pan'), [
      { state: State.BEGAN },
      { state: State.ACTIVE, translationX: 0, translationY: 0 },
      { state: State.ACTIVE, translationX: 40, translationY: 0 },
    ]);
    expect(place().transform).toEqual(expect.arrayContaining([{ translateX: 40 }]));

    // 300 wide at 2.5x can move 225 either way, and no further.
    await fire(gesture('pan'), [
      { state: State.BEGAN },
      { state: State.ACTIVE, translationX: 0, translationY: 0 },
      { state: State.ACTIVE, translationX: 5000, translationY: 0 },
    ]);
    expect(place().transform).toEqual(expect.arrayContaining([{ translateX: 225 }]));
  });
});

describe('pulling the picture down', () => {
  it('follows the finger', async () => {
    const { gesture } = await mount();
    await fire(gesture('pull'), [
      { state: State.BEGAN },
      { state: State.ACTIVE, translationY: 40 },
      { state: State.ACTIVE, translationY: 90 },
    ]);
    expect(drag.get()).toBe(90);
  });

  it('never goes above where it was, however far up the finger goes', async () => {
    const { gesture } = await mount();
    await fire(gesture('pull'), [
      { state: State.BEGAN },
      { state: State.ACTIVE, translationY: 0 },
      { state: State.ACTIVE, translationY: -60 },
    ]);
    expect(drag.get()).toBe(0);
  });

  it('closes the viewer when it is pulled far enough, once it has gone', async () => {
    const { onDismiss, gesture } = await mount();
    await fire(gesture('pull'), [
      { state: State.BEGAN },
      { state: State.ACTIVE, translationY: 200 },
      { state: State.END, translationY: 200, velocityY: 100 },
    ]);
    expect(onDismiss).not.toHaveBeenCalled();
    await act(async () => void jest.advanceTimersByTime(400));
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it('closes on a quick flick even when it was not pulled far', async () => {
    const { onDismiss, gesture } = await mount();
    await fire(gesture('pull'), [
      { state: State.BEGAN },
      { state: State.ACTIVE, translationY: 40 },
      { state: State.END, translationY: 40, velocityY: 2000 },
    ]);
    await act(async () => void jest.advanceTimersByTime(400));
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it('springs back when the pull is small and slow', async () => {
    const { onDismiss, gesture } = await mount();
    await fire(gesture('pull'), [
      { state: State.BEGAN },
      { state: State.ACTIVE, translationY: 30 },
      { state: State.END, translationY: 30, velocityY: 50 },
    ]);
    await act(async () => void jest.advanceTimersByTime(3000));
    expect(onDismiss).not.toHaveBeenCalled();
    expect(drag.get()).toBeCloseTo(0, 0);
  });

  it('can be taken up again while it is still moving: it carries on from where it is', async () => {
    const { gesture } = await mount();
    // Still on its way back, 50 points down.
    drag.set(50);
    await fire(gesture('pull'), [
      { state: State.BEGAN },
      { state: State.ACTIVE, translationY: 0 },
      { state: State.ACTIVE, translationY: 20 },
    ]);
    expect(drag.get()).toBe(70);
  });

  it('goes at once under reduced motion', async () => {
    jest.mocked(usePrefersReducedMotion).mockReturnValue(true);
    const { onDismiss, gesture } = await mount();
    await fire(gesture('pull'), [
      { state: State.BEGAN },
      { state: State.ACTIVE, translationY: 200 },
      { state: State.END, translationY: 200, velocityY: 100 },
    ]);
    await act(async () => void jest.advanceTimersByTime(50));
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });
});

describe('a page that is not on screen', () => {
  it('is whole, and does not move with the pull', async () => {
    const { gesture } = await mount(false);
    await fire(gesture('pull'), [
      { state: State.BEGAN },
      { state: State.ACTIVE, translationY: 90 },
    ]);
    const style = screen.getByTestId('zoom-image-Look 1').props.jestAnimatedStyle?.value;
    expect(style.transform).toEqual(expect.arrayContaining([{ translateY: 0 }, { scale: 1 }]));
  });
});

describe('dimFor', () => {
  it('is whole at rest, and fades as the picture is pulled, to nothing', () => {
    expect(dimFor(0, 800)).toBe(1);
    expect(dimFor(140, 800)).toBeCloseTo(0.5);
    expect(dimFor(280, 800)).toBe(0);
    expect(dimFor(900, 800)).toBe(0);
  });

  it('ignores a pull the wrong way, and a frame not measured yet', () => {
    expect(dimFor(-50, 800)).toBe(1);
    expect(dimFor(100, 0)).toBe(1);
  });
});
