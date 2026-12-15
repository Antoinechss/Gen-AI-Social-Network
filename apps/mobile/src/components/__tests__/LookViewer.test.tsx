import { StyleSheet, type ViewStyle } from 'react-native';
import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { State } from 'react-native-gesture-handler';
import { fireGestureHandler, getByGestureTestId } from 'react-native-gesture-handler/jest-utils';

import { LookViewer } from '@/components/spawn/LookViewer';
import { space, touchTarget } from '@/theme';

// An iPhone with a notch: 390 x 844 points, 59 above and 34 below.
const PHONE = { width: 390, height: 844 };
jest.mock('react-native-safe-area-context', () => ({
  SafeAreaProvider: ({ children }: { children: React.ReactNode }) => children,
  useSafeAreaInsets: () => ({ top: 59, bottom: 34, left: 0, right: 0 }),
}));
jest.mock('react-native/Libraries/Utilities/useWindowDimensions', () => ({
  __esModule: true,
  default: () => ({ ...PHONE, scale: 3, fontScale: 1 }),
}));

const LOOKS = [
  { id: 'a', image_url: 'http://127.0.0.1:4011/a.jpg' },
  { id: 'b', image_url: 'http://127.0.0.1:4011/b.jpg' },
  { id: 'c', image_url: 'http://127.0.0.1:4011/c.jpg' },
];

async function open(props: Partial<React.ComponentProps<typeof LookViewer>> = {}) {
  const onChoose = jest.fn();
  const onClose = jest.fn();
  const view = await render(
    <LookViewer
      looks={LOOKS}
      start={0}
      chosenId={null}
      onChoose={onChoose}
      onClose={onClose}
      {...props}
    />,
  );
  return { onChoose, onClose, ...view };
}

const swipeTo = (page: number) =>
  fireEvent(screen.getByTestId('look-pager'), 'momentumScrollEnd', {
    nativeEvent: { contentOffset: { x: page * PHONE.width, y: 0 } },
  });

describe('LookViewer', () => {
  it('opens on the tapped look, with every look a swipe away', async () => {
    await open({ start: 1 });
    expect(screen.getByText('Look 2 of 3')).toBeTruthy();
    for (const name of ['Look 1', 'Look 2', 'Look 3']) {
      expect(screen.getByTestId(`zoom-image-${name}`)).toBeTruthy();
    }
    expect(screen.getByRole('button', { name: 'Choose look 2' })).toBeTruthy();
  });

  it('follows the swipe: the counter and the choose button name the look on screen', async () => {
    await open();
    await swipeTo(2);
    expect(screen.getByText('Look 3 of 3')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Choose look 3' })).toBeTruthy();
    await swipeTo(1);
    expect(screen.getByText('Look 2 of 3')).toBeTruthy();
  });

  it('chooses the look it shows', async () => {
    const { onChoose, onClose } = await open();
    await swipeTo(1);
    await fireEvent.press(screen.getByRole('button', { name: 'Choose look 2' }));
    expect(onChoose).toHaveBeenCalledWith('b');
    expect(onClose).not.toHaveBeenCalled();
  });

  it('says which look is already chosen', async () => {
    await open({ chosenId: 'a' });
    expect(screen.getByRole('button', { name: 'Look 1 chosen' })).toBeTruthy();
  });

  it('closes to return to the pick screen', async () => {
    const { onClose } = await open();
    await fireEvent.press(screen.getByRole('button', { name: 'Close' }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('keeps the close button below the notch, big enough to hit', async () => {
    await open();
    const top = StyleSheet.flatten(screen.getByTestId('viewer-top').props.style);
    expect(top.paddingTop).toBe(59 + space.sm);
    const close = StyleSheet.flatten(
      screen.getByRole('button', { name: 'Close' }).props.style as ViewStyle,
    );
    expect(close?.width).toBeGreaterThanOrEqual(touchTarget);
    expect(close?.height).toBeGreaterThanOrEqual(touchTarget);
    // The choose button clears the home bar the same way.
    const bottom = StyleSheet.flatten(screen.getByTestId('viewer-bottom').props.style);
    expect(bottom.paddingBottom).toBe(34 + space.lg);
  });

  it('closes with the system back (Android) or the modal’s own request to close', async () => {
    const { onClose } = await open();
    screen.getByTestId('look-viewer').props.onRequestClose();
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  describe('swiping down', () => {
    beforeEach(() => jest.useFakeTimers());
    afterEach(() => jest.useRealTimers());

    const pull = (events: object[]) =>
      act(async () => {
        fireGestureHandler(getByGestureTestId('Look 1:pull'), events as never);
        jest.advanceTimersByTime(500);
      });

    it('closes the viewer when the look on screen is swiped down', async () => {
      const { onClose } = await open();
      await pull([
        { state: State.BEGAN },
        { state: State.ACTIVE, translationY: 0 },
        { state: State.ACTIVE, translationY: 300 },
        { state: State.END, translationY: 300, velocityY: 200 },
      ]);
      expect(onClose).toHaveBeenCalledTimes(1);
    });

    it('leaves it open when the swipe is short and slow', async () => {
      const { onClose } = await open();
      await pull([
        { state: State.BEGAN },
        { state: State.ACTIVE, translationY: 0 },
        { state: State.ACTIVE, translationY: 40 },
        { state: State.END, translationY: 40, velocityY: 30 },
      ]);
      expect(onClose).not.toHaveBeenCalled();
    });
  });
});
