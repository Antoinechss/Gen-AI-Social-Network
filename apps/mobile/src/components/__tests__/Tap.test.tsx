import { act, render, screen, userEvent } from '@testing-library/react-native';
import { StyleSheet } from 'react-native';

import { Tap, Text } from '@/components/ui';
import { event, one, send } from '@/test/gestures';
import { usePrefersReducedMotion } from '@/theme/motion';

jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => false) }));

const opacityOf = (name: string) =>
  StyleSheet.flatten(screen.getByRole('button', { name }).props.style)?.opacity;

describe('Tap', () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  it('dims while a finger is on it', async () => {
    await render(
      <Tap accessibilityRole="button" accessibilityLabel="Open" onPress={() => undefined}>
        <Text>Open</Text>
      </Tap>,
    );
    expect(opacityOf('Open')).toBeUndefined();
    await send(screen.getByRole('button', { name: 'Open' }), 'responderGrant', event(one(10)));
    expect(opacityOf('Open')).toBe(0.6);
  });

  it('is whole again after a press, which still presses', async () => {
    const onPress = jest.fn();
    const user = userEvent.setup({ advanceTimers: jest.advanceTimersByTime });
    await render(
      <Tap accessibilityRole="button" accessibilityLabel="Open" onPress={onPress}>
        <Text>Open</Text>
      </Tap>,
    );
    await user.press(screen.getByRole('button', { name: 'Open' }));
    expect(onPress).toHaveBeenCalledTimes(1);
    expect(opacityOf('Open')).toBeUndefined();
  });

  it('keeps its own style, also when that is a function, and takes another dimming', async () => {
    await render(
      <Tap
        accessibilityRole="button"
        accessibilityLabel="Tile"
        pressedOpacity={0.8}
        style={({ pressed }) => ({ width: pressed ? 10 : 20 })}
      >
        <Text>Tile</Text>
      </Tap>,
    );
    expect(StyleSheet.flatten(screen.getByRole('button', { name: 'Tile' }).props.style)).toEqual({
      width: 20,
      transform: [{ scale: 1 }],
    });
    await send(screen.getByRole('button', { name: 'Tile' }), 'responderGrant', event(one(10)));
    expect(
      StyleSheet.flatten(screen.getByRole('button', { name: 'Tile' }).props.style),
    ).toMatchObject({ width: 10, opacity: 0.8 });
  });

  describe('the give under the finger', () => {
    const scaleOf = (name: string) =>
      screen.getByRole('button', { name }).props.jestAnimatedStyle?.value?.transform?.[0]?.scale;

    it('shrinks while pressed and springs back after', async () => {
      jest.useFakeTimers();
      await render(
        <Tap accessibilityRole="button" accessibilityLabel="Go" pressedScale={0.9}>
          <Text>Go</Text>
        </Tap>,
      );
      expect(scaleOf('Go')).toBe(1);
      await send(screen.getByRole('button', { name: 'Go' }), 'responderGrant', event(one(10)));
      await act(async () => void jest.advanceTimersByTime(600));
      expect(scaleOf('Go')).toBeLessThan(0.95);
      const user = userEvent.setup({ advanceTimers: jest.advanceTimersByTime });
      await user.press(screen.getByRole('button', { name: 'Go' }));
      await act(async () => void jest.advanceTimersByTime(2000));
      expect(scaleOf('Go')).toBeCloseTo(1, 1);
      jest.useRealTimers();
    });

    it('stays put under reduced motion (it still dims)', async () => {
      jest.useFakeTimers();
      jest.mocked(usePrefersReducedMotion).mockReturnValue(true);
      await render(
        <Tap accessibilityRole="button" accessibilityLabel="Go">
          <Text>Go</Text>
        </Tap>,
      );
      await send(screen.getByRole('button', { name: 'Go' }), 'responderGrant', event(one(10)));
      await act(async () => void jest.advanceTimersByTime(600));
      expect(scaleOf('Go')).toBe(1);
      expect(opacityOf('Go')).toBe(0.6);
      jest.useRealTimers();
    });
  });
});
